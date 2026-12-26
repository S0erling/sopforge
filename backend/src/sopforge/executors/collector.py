"""Collect normalized source items and persist content-addressed snapshots."""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import re
import socket
import xml.etree.ElementTree as ET
from pathlib import Path, PureWindowsPath
from typing import Any

import httpx

from sopforge.config import Settings
from sopforge.domain.errors import StepExecutionError
from sopforge.domain.models import SourceSnapshot
from sopforge.storage import Storage

from .base import ExecutionContext, StepExecutor, StepResult

_MAX_BYTES = 2 * 1024 * 1024
_TIMEOUT = 10.0


async def _public_address(url: httpx.URL) -> str:
    host = url.raw_host.decode("ascii")
    if url.scheme not in {"http", "https"} or not host or url.userinfo or "%" in host:
        raise StepExecutionError("Expected an HTTP(S) feed URL without credentials or zone IDs")
    if host.rstrip(".").lower() == "localhost" or host.rstrip(".").endswith(".localhost"):
        raise StepExecutionError("SSRF: localhost is forbidden")
    try:
        addresses = [ipaddress.ip_address(host)]
    except ValueError:
        records = await asyncio.to_thread(
            socket.getaddrinfo,
            host,
            url.port or (443 if url.scheme == "https" else 80),
            type=socket.SOCK_STREAM,
        )
        addresses = [ipaddress.ip_address(record[4][0]) for record in records]
    if not addresses:
        raise StepExecutionError("Feed host did not resolve")
    for ip in addresses:
        if (
            not ip.is_global
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_private
            or ip.is_unspecified
            or str(ip) in {"169.254.169.254", "168.63.129.16"}
            or (ip.version == 6 and (ip.ipv4_mapped or ip.sixtofour or ip.is_site_local))
        ):
            raise StepExecutionError(f"SSRF: blocked feed address {ip}")
    return str(addresses[0])


async def _fetch(uri: str, transport: httpx.AsyncBaseTransport | None) -> str:
    async with asyncio.timeout(_TIMEOUT):
        url = httpx.URL(uri)
        # Pin the checked address to prevent DNS rebinding. Host and SNI stay on the
        # original authority so that virtual hosting and TLS verification still work.
        pinned = url.copy_with(host=await _public_address(url))
        headers = {"Host": url.netloc.decode("ascii"), "Accept-Encoding": "identity"}
        async with (
            httpx.AsyncClient(
                transport=transport, trust_env=False, follow_redirects=False, timeout=_TIMEOUT
            ) as client,
            client.stream(
                "GET", pinned, headers=headers, extensions={"sni_hostname": url.raw_host.decode()}
            ) as response,
        ):
            response.raise_for_status()
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                raise StepExecutionError("Compressed feeds are not accepted")
            if int(response.headers.get("content-length", 0)) > _MAX_BYTES:
                raise StepExecutionError("Feed exceeds 2 MB")
            body = bytearray()
            async for chunk in response.aiter_bytes():
                if len(body) + len(chunk) > _MAX_BYTES:
                    raise StepExecutionError("Feed exceeds 2 MB")
                body.extend(chunk)
            return body.decode("utf-8-sig")


def _local_path(root: Path, value: str) -> Path:
    windows = PureWindowsPath(value)
    if (
        ".." in windows.parts
        or windows.drive.startswith("\\\\")
        or windows.is_reserved()
        or ":" in value[len(windows.drive) :]
        or (windows.drive and not windows.root)
    ):
        raise StepExecutionError("Unsafe local file path")
    root = root.resolve()
    path = (root / value).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise StepExecutionError("Local file is missing or outside the collector root")
    return path


class _FeedBuilder(ET.TreeBuilder):
    def doctype(self, name: str, pubid: str | None, system: str | None) -> None:
        raise StepExecutionError("XML DTDs and external entities are forbidden")


def _xml_items(text: str) -> list[dict[str, str]]:
    root = ET.fromstring(text, parser=ET.XMLParser(target=_FeedBuilder()))
    items = []
    for entry in root.iter():
        if entry.tag.rsplit("}", 1)[-1] not in {"item", "entry"}:
            continue
        fields = {}
        for child in entry:
            name = child.tag.rsplit("}", 1)[-1]
            if name == "link" and child.get("rel", "alternate") != "alternate":
                continue
            fields[name] = child.get("href") or "".join(child.itertext()).strip()
        items.append(fields)
    return items


def _parse(data: Any, fmt: str) -> list[Any]:
    if isinstance(data, str):
        text = data.strip()
        if fmt in {"rss", "atom", "xml"} or (not fmt and text.startswith("<")):
            return _xml_items(text)
        if fmt == "json" or (not fmt and text.startswith(("[", "{"))):
            data = json.loads(text)
        else:
            return [part for part in re.split(r"\n\s*\n|\n(?=#+ )", text) if part.strip()]
    if isinstance(data, dict):
        data = data.get("items", data.get("entries", [data]))
    if not isinstance(data, list):
        raise StepExecutionError("Expected a feed, text, or array of items")
    return data


def _normalize(raw: Any, source: str) -> dict[str, str]:
    if isinstance(raw, str):
        title, _, summary = raw.strip().partition("\n")
        raw = {"title": title.lstrip("# "), "summary": summary.strip() or title}
    if not isinstance(raw, dict):
        raise StepExecutionError("Each source item must be an object or text")

    def first(*keys: str) -> str:
        return next((str(raw[k]).strip() for k in keys if raw.get(k) not in (None, "")), "")

    url = first("url", "link")
    summary = first("summary", "description", "content", "encoded", "text")
    title = first("title", "name") or summary[:80] or url
    if not title:
        raise StepExecutionError("Source item needs a title, summary or URL")
    return {
        "id": first("id", "guid") or url or hashlib.sha256(title.encode()).hexdigest(),
        "title": title,
        "summary": summary,
        "url": url,
        "published_at": first("published_at", "pubDate", "published", "updated", "date"),
        "source": first("source") or source,
    }


def _diff(previous: list[dict], current: list[dict]) -> dict[str, Any]:
    old = {item["id"]: item for item in previous}
    new = {item["id"]: item for item in current}
    if len(new) != len(current):
        raise StepExecutionError("Duplicate item IDs in source")
    return {
        "added": [item for key, item in new.items() if key not in old],
        "removed": [item for key, item in old.items() if key not in new],
        "changed": [
            {"id": key, "before": old[key], "after": item}
            for key, item in new.items()
            if key in old and old[key] != item
        ],
        "unchanged_count": sum(old.get(key) == item for key, item in new.items()),
    }


class CollectorExecutor(StepExecutor):
    step_type = "collector"

    def __init__(
        self,
        storage: Storage,
        settings: Settings,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.storage = storage
        self.settings = settings
        self.transport = transport

    async def execute(self, context: ExecutionContext) -> StepResult:
        cfg = context.resolved_config
        mode = cfg.get("source_type", cfg.get("mode", "inline"))
        uri = cfg.get("source_uri")
        fmt = str(cfg.get("format") or "").lower()
        try:
            if mode == "inline":
                data = cfg.get("items", cfg.get("inline", cfg.get("content", [])))
                uri = uri or f"inline://{context.workflow.id}/{context.step.id}"
            elif mode == "local_file":
                path = _local_path(self.settings.collector_root, cfg.get("path") or uri or "")
                data = await asyncio.to_thread(path.read_text, encoding="utf-8-sig")
                uri = uri or path.as_uri()
                fmt = fmt or path.suffix.lower().lstrip(".")
            elif mode == "http_feed":
                if not self.settings.allow_remote_fetch:
                    raise StepExecutionError("Remote fetch is disabled")
                url = cfg.get("url") or uri
                data = await _fetch(url, self.transport)
                uri = uri or url
            else:
                raise StepExecutionError(f"Unsupported collector source type: {mode}")
            items = [_normalize(item, uri) for item in _parse(data, fmt)]
        except (
            ValueError,
            TypeError,
            OSError,
            httpx.HTTPError,
            httpx.InvalidURL,
            ET.ParseError,
        ) as exc:
            raise StepExecutionError(f"Unable to collect source: {exc}") from exc
        encoded = json.dumps(items, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        snapshot = SourceSnapshot(
            source_uri=uri,
            content=items,
            content_hash=hashlib.sha256(encoded.encode()).hexdigest(),
            metadata={"run_id": context.run_id, "source_type": mode, "count": len(items)},
        )
        with self.storage.transaction():
            previous = self.storage.get_latest_snapshot(uri)
            diff = _diff(previous.content if previous else [], items)
            self.storage.save_snapshot(snapshot)
        return StepResult(
            output={
                "source_uri": uri,
                "items": items,
                "count": len(items),
                "diff": diff,
                "snapshot_id": snapshot.snapshot_id,
                "content_hash": snapshot.content_hash,
                "previous_snapshot_id": previous.snapshot_id if previous else None,
            }
        )
