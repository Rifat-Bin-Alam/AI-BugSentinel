"""Download and optionally sample the official LogHub HDFS_v1 dataset from Zenodo.

Usage examples:
    python scripts/download_dataset.py --mode subset --max-lines 250000 --also-create-sample
    python scripts/download_dataset.py --mode full
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import struct
import time
import zipfile
import zlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pandas as pd
import requests

DEFAULT_ZENODO_URL = "https://zenodo.org/records/8196385/files/HDFS_v1.zip?download=1"
BLOCK_ID_RE = re.compile(r"(blk_-?\d+)")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _request_with_retry(
    session: requests.Session,
    url: str,
    headers: dict[str, str] | None = None,
    stream: bool = False,
    retries: int = 3,
    timeout: int = 60,
) -> requests.Response:
    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            resp = session.get(url, headers=headers or {}, stream=stream, timeout=timeout)
            resp.raise_for_status()
            return resp
        except Exception as exc:  # noqa: BLE001
            last_err = exc
            if attempt < retries:
                wait = attempt * 3
                print(f"  [retry {attempt}/{retries}] {exc} — waiting {wait}s...")
                time.sleep(wait)
    raise RuntimeError(f"Failed after {retries} attempts for {url}: {last_err}") from last_err


def _read_zip_central_directory(
    session: requests.Session, url: str
) -> tuple[int, dict[str, dict[str, int]]]:
    head = session.head(url, allow_redirects=True, timeout=30)
    head.raise_for_status()
    total_size = int(head.headers["Content-Length"])

    tail_len = min(65536, total_size)
    tail_resp = _request_with_retry(
        session,
        url,
        headers={"Range": f"bytes={total_size - tail_len}-{total_size - 1}"},
        timeout=60,
    )
    if tail_resp.status_code != 206:
        raise RuntimeError(f"Server did not honor HTTP Range (status={tail_resp.status_code})")

    tail = tail_resp.content
    eocd_idx = tail.rfind(b"PK\x05\x06")
    if eocd_idx == -1:
        raise RuntimeError("Could not locate ZIP End of Central Directory record.")

    _, _, _, entries_total, _, cd_offset, _ = struct.unpack("<HHHHIIH", tail[eocd_idx + 4 : eocd_idx + 22])
    pos = cd_offset - (total_size - tail_len)
    if pos < 0:
        raise RuntimeError("ZIP central directory spans beyond fetched tail buffer.")

    entries: dict[str, dict[str, int]] = {}
    for _ in range(entries_total):
        if tail[pos : pos + 4] != b"PK\x01\x02":
            break
        comp_method = struct.unpack("<H", tail[pos + 10 : pos + 12])[0]
        comp_size, uncomp_size, fname_len, extra_len, comment_len = struct.unpack(
            "<IIHHH", tail[pos + 20 : pos + 34]
        )
        local_offset = struct.unpack("<I", tail[pos + 42 : pos + 46])[0]
        fname = tail[pos + 46 : pos + 46 + fname_len].decode("utf-8", errors="replace")
        entries[fname] = {
            "comp_method": comp_method,
            "comp_size": comp_size,
            "uncomp_size": uncomp_size,
            "local_offset": local_offset,
        }
        pos += 46 + fname_len + extra_len + comment_len

    return total_size, entries


def _download_zip_member(
    session: requests.Session,
    url: str,
    entry: dict[str, int],
    output_path: Path,
    max_lines: int | None = None,
) -> int:
    """Stream-download and decompress a single ZIP member via HTTP Range."""
    start = entry["local_offset"]
    # Fetch local header + compressed payload (enough slack for local header extra fields).
    end = start + 30 + 1024 + entry["comp_size"]
    resp = _request_with_retry(
        session,
        url,
        headers={"Range": f"bytes={start}-{end}"},
        stream=True,
        timeout=90,
    )

    decompressor = zlib.decompressobj(-15) if entry["comp_method"] == 8 else None
    header_buf = bytearray()
    data_offset: int | None = None
    lines_written = 0
    partial_line = b""
    bytes_read_from_member = 0
    comp_limit = entry["comp_size"]

    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("wb") as out_handle:
        for chunk in resp.iter_content(chunk_size=128 * 1024):
            if not chunk:
                continue

            if data_offset is None:
                header_buf.extend(chunk)
                if len(header_buf) < 30:
                    continue
                fname_len, extra_len = struct.unpack("<HH", header_buf[26:30])
                needed = 30 + fname_len + extra_len
                if len(header_buf) < needed:
                    continue
                data_offset = needed
                payload = bytes(header_buf[data_offset:])
                header_buf.clear()
            else:
                payload = chunk

            if not payload:
                continue

            remaining = comp_limit - bytes_read_from_member
            if remaining <= 0:
                break
            if len(payload) > remaining:
                payload = payload[:remaining]
            bytes_read_from_member += len(payload)

            decoded = decompressor.decompress(payload) if decompressor is not None else payload
            if not decoded:
                continue

            if max_lines is None:
                out_handle.write(decoded)
            else:
                combined = partial_line + decoded
                parts = combined.split(b"\n")
                partial_line = parts.pop()
                for line in parts:
                    out_handle.write(line + b"\n")
                    lines_written += 1
                    if lines_written >= max_lines:
                        resp.close()
                        return lines_written

        if max_lines is None and decompressor is not None:
            out_handle.write(decompressor.flush())
        elif max_lines is not None and lines_written < max_lines:
            tail = decompressor.flush() if decompressor is not None else b""
            remaining_bytes = partial_line + tail
            if remaining_bytes:
                for line in remaining_bytes.split(b"\n"):
                    if not line:
                        continue
                    out_handle.write(line + b"\n")
                    lines_written += 1
                    if lines_written >= max_lines:
                        break

    resp.close()
    if max_lines is None:
        with output_path.open("rb") as count_handle:
            lines_written = sum(1 for _ in count_handle)
    return lines_written


def _download_full_and_extract(
    session: requests.Session,
    url: str,
    raw_dir: Path,
    max_lines: int | None,
) -> dict[str, int]:
    """Fallback: download full HDFS_v1.zip and extract required files."""
    zip_path = raw_dir / "HDFS_v1.zip"
    print(f"Downloading full archive to {zip_path} (~178 MiB)...")
    resp = _request_with_retry(session, url, stream=True, timeout=120)
    with zip_path.open("wb") as handle:
        for chunk in resp.iter_content(chunk_size=1024 * 1024):
            if chunk:
                handle.write(chunk)
    resp.close()

    counts: dict[str, int] = {}
    with zipfile.ZipFile(zip_path, "r") as zf:
        for member, target in [
            ("preprocessed/anomaly_label.csv", raw_dir / "anomaly_label.csv"),
            ("preprocessed/HDFS.log_templates.csv", raw_dir / "HDFS.log_templates.csv"),
        ]:
            target.write_bytes(zf.read(member))
            with target.open("rb") as f:
                counts[target.name] = sum(1 for _ in f)

        log_target = raw_dir / ("HDFS.log" if max_lines is None else "HDFS_subset.log")
        lines_written = 0
        with zf.open("HDFS.log", "r") as src, log_target.open("wb") as dst:
            for line in src:
                dst.write(line)
                lines_written += 1
                if max_lines is not None and lines_written >= max_lines:
                    break
        counts[log_target.name] = lines_written
    return counts


def create_sample_dataset(
    subset_log: Path,
    labels_csv: Path,
    templates_csv: Path,
    sample_dir: Path,
    sample_lines: int,
) -> dict[str, Any]:
    """Create a small, verbatim sample dataset suitable for committing to GitHub."""
    sample_dir.mkdir(parents=True, exist_ok=True)
    sample_log = sample_dir / "hdfs_sample.log"
    sample_labels = sample_dir / "hdfs_sample_labels.csv"
    sample_templates = sample_dir / "hdfs_templates.csv"

    block_ids: set[str] = set()
    lines_written = 0
    with subset_log.open("r", encoding="utf-8", errors="replace") as src, sample_log.open(
        "w", encoding="utf-8"
    ) as dst:
        for line in src:
            dst.write(line)
            match = BLOCK_ID_RE.search(line)
            if match:
                block_ids.add(match.group(1))
            lines_written += 1
            if lines_written >= sample_lines:
                break

    labels_df = pd.read_csv(labels_csv)
    matched = labels_df[labels_df["BlockId"].astype(str).isin(block_ids)].copy()
    matched.to_csv(sample_labels, index=False)

    sample_templates.write_bytes(templates_csv.read_bytes())

    label_counts = matched["Label"].value_counts().to_dict()
    return {
        "sample_log": str(sample_log),
        "sample_log_bytes": sample_log.stat().st_size,
        "sample_lines": lines_written,
        "sample_blocks_matched": int(len(matched)),
        "sample_label_counts": {k: int(v) for k, v in label_counts.items()},
    }


def _build_complete_blocks_subset(
    session: requests.Session,
    url: str,
    raw_dir: Path,
    num_blocks: int,
) -> dict[str, Any]:
    """Download HDFS_v1.zip (if needed) and extract ALL raw lines for the first N unique blocks."""
    zip_path = raw_dir / "HDFS_v1.zip"
    if not zip_path.exists():
        print(f"Downloading full archive to {zip_path} (~178 MiB)...")
        resp = _request_with_retry(session, url, stream=True, timeout=180)
        with zip_path.open("wb") as handle:
            for chunk in resp.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    handle.write(chunk)
        resp.close()
    else:
        print(f"Using cached archive: {zip_path} ({zip_path.stat().st_size / (1024 * 1024):.2f} MiB)")

    labels_path = raw_dir / "anomaly_label.csv"
    templates_path = raw_dir / "HDFS.log_templates.csv"
    out_log = raw_dir / f"HDFS_complete_{num_blocks // 1000}k_blocks.log"

    with zipfile.ZipFile(zip_path, "r") as zf:
        if not labels_path.exists():
            labels_path.write_bytes(zf.read("preprocessed/anomaly_label.csv"))
        if not templates_path.exists():
            templates_path.write_bytes(zf.read("preprocessed/HDFS.log_templates.csv"))

        print(f"Pass 1: Collecting first {num_blocks:,} unique BlockIds from HDFS.log inside ZIP...")
        selected_blocks: set[str] = set()
        pass1_lines = 0
        with zf.open("HDFS.log", "r") as src:
            for raw_line in src:
                pass1_lines += 1
                match = BLOCK_ID_RE.search(raw_line.decode("utf-8", errors="replace"))
                if match:
                    bid = match.group(1)
                    if bid not in selected_blocks:
                        selected_blocks.add(bid)
                        if len(selected_blocks) >= num_blocks:
                            break
        print(
            f"  Collected {len(selected_blocks):,} unique BlockIds after scanning {pass1_lines:,} lines."
        )

        # Encode selected IDs as bytes for fast substring pre-filtering in Pass 2.
        selected_bytes = {bid.encode("ascii") for bid in selected_blocks}
        print(
            f"Pass 2: Scanning full HDFS.log to extract complete lifecycles -> {out_log} ..."
        )
        total_scanned = 0
        total_written = 0
        matched_seen: set[bytes] = set()
        with zf.open("HDFS.log", "r") as src, out_log.open("wb") as dst:
            for raw_line in src:
                total_scanned += 1
                if b"blk_" in raw_line:
                    text = raw_line.decode("ascii", errors="ignore")
                    match = BLOCK_ID_RE.search(text)
                    if match:
                        bid_b = match.group(1).encode("ascii")
                        if bid_b in selected_bytes:
                            dst.write(raw_line)
                            matched_seen.add(bid_b)
                            total_written += 1
                if total_scanned % 2_000_000 == 0:
                    print(
                        f"  Scanned {total_scanned:,} lines | written {total_written:,} lines..."
                    )

    print(
        f"Done! Scanned {total_scanned:,} lines, wrote {total_written:,} complete-lifecycle lines "
        f"for {len(matched_seen):,} unique blocks."
    )
    return {
        "log_path": str(out_log),
        "labels_path": str(labels_path),
        "templates_path": str(templates_path),
        "num_blocks_requested": num_blocks,
        "num_blocks_extracted": len(matched_seen),
        "pass1_lines_scanned": pass1_lines,
        "total_hdfs_lines_scanned": total_scanned,
        "lines_written": total_written,
        "output_size_bytes": out_log.stat().st_size,
        "output_sha256": _sha256_file(out_log),
    }


def _build_full_timeline_subset(
    session: requests.Session,
    url: str,
    raw_dir: Path,
    stride: int,
) -> dict[str, Any]:
    """Extract complete lifecycles across the full 38.7h HDFS_v1 timeline using chronological stride.

    Purely unbiased chronological sampling (every Nth block, no label-conditioned filtering),
    plus a separate zero-shot stress file for ultra-rare anomaly types missed by the stride.
    """
    if stride < 1:
        raise ValueError(f"stride must be >= 1, got {stride}")

    zip_path = raw_dir / "HDFS_v1.zip"
    if not zip_path.exists():
        print(f"Downloading full archive to {zip_path} (~178 MiB)...")
        resp = _request_with_retry(session, url, stream=True, timeout=180)
        with zip_path.open("wb") as handle:
            for chunk in resp.iter_content(chunk_size=1024 * 1024):
                if chunk:
                    handle.write(chunk)
        resp.close()
    else:
        print(f"Using cached archive: {zip_path} ({zip_path.stat().st_size / (1024 * 1024):.2f} MiB)")

    labels_path = raw_dir / "anomaly_label.csv"
    templates_path = raw_dir / "HDFS.log_templates.csv"
    out_log = raw_dir / f"HDFS_full_timeline_stride{stride}.log"
    meta_csv = raw_dir / "block_metadata.csv"
    rare_log = raw_dir / "rare_unseen_blocks.log"
    rare_csv = raw_dir / "rare_unseen_types.csv"

    with zipfile.ZipFile(zip_path, "r") as zf:
        if not labels_path.exists():
            labels_path.write_bytes(zf.read("preprocessed/anomaly_label.csv"))
        if not templates_path.exists():
            templates_path.write_bytes(zf.read("preprocessed/HDFS.log_templates.csv"))

        with zf.open("preprocessed/Event_traces.csv", "r") as trace_f:
            traces = pd.read_csv(trace_f, usecols=["BlockId", "Label", "Type"])

        traces = traces.reset_index(drop=True)
        traces["timeline_index"] = traces.index
        traces["decile"] = pd.qcut(traces["timeline_index"], 10, labels=False).astype(int)
        traces["anomaly_type"] = (
            traces["Type"].fillna("").astype(str).str.replace(r"\.0$", "", regex=True)
        )

        selected_df = traces.iloc[::stride].copy().reset_index(drop=True)
        selected_df[["BlockId", "timeline_index", "decile", "anomaly_type"]].rename(
            columns={"BlockId": "entity_id"}
        ).to_csv(meta_csv, index=False)

        # Identify official anomaly types absent from the stride sample for zero-shot stress test.
        all_types = set(traces.loc[traces["Label"] == "Fail", "anomaly_type"]) - {""}
        selected_types = set(selected_df.loc[selected_df["Label"] == "Fail", "anomaly_type"]) - {""}
        missing_types = sorted(all_types - selected_types)
        rare_df = traces[
            (traces["Label"] == "Fail") & (traces["anomaly_type"].isin(missing_types))
        ].copy()
        rare_df[["BlockId", "timeline_index", "decile", "anomaly_type"]].rename(
            columns={"BlockId": "entity_id"}
        ).to_csv(rare_csv, index=False)

        selected_bytes = {bid.encode("ascii") for bid in selected_df["BlockId"].astype(str)}
        rare_bytes = {bid.encode("ascii") for bid in rare_df["BlockId"].astype(str)}

        print(
            f"Selected {len(selected_bytes):,} blocks (stride={stride}) across 10 deciles "
            f"| {len(selected_types)}/{len(all_types)} anomaly types covered."
        )
        print(
            f"Ultra-rare unseen types ({len(missing_types)}: {missing_types}) -> "
            f"{len(rare_bytes)} stress-test blocks."
        )
        print(f"Streaming full HDFS.log once -> {out_log} ...")

        total_scanned = 0
        total_written = 0
        rare_written = 0
        with (
            zf.open("HDFS.log", "r") as src,
            out_log.open("wb") as dst,
            rare_log.open("wb") as rare_dst,
        ):
            for raw_line in src:
                total_scanned += 1
                if b"blk_" in raw_line:
                    text = raw_line.decode("ascii", errors="ignore")
                    match = BLOCK_ID_RE.search(text)
                    if match:
                        bid_b = match.group(1).encode("ascii")
                        if bid_b in selected_bytes:
                            dst.write(raw_line)
                            total_written += 1
                        if bid_b in rare_bytes:
                            rare_dst.write(raw_line)
                            rare_written += 1
                if total_scanned % 2_000_000 == 0:
                    print(
                        f"  Scanned {total_scanned:,} lines | main={total_written:,} | rare={rare_written:,}"
                    )

    print(
        f"Done! Scanned {total_scanned:,} lines -> wrote {total_written:,} main lines "
        f"and {rare_written:,} rare zero-shot stress lines."
    )
    return {
        "log_path": str(out_log),
        "labels_path": str(labels_path),
        "templates_path": str(templates_path),
        "block_metadata_csv": str(meta_csv),
        "rare_log_path": str(rare_log),
        "rare_types_csv": str(rare_csv),
        "stride": stride,
        "selected_blocks": int(len(selected_bytes)),
        "total_hdfs_lines_scanned": total_scanned,
        "lines_written": total_written,
        "rare_blocks": int(len(rare_bytes)),
        "rare_lines_written": rare_written,
        "anomaly_types_in_stride": sorted(selected_types),
        "anomaly_types_missing_for_zero_shot": missing_types,
        "output_size_bytes": out_log.stat().st_size,
        "output_sha256": _sha256_file(out_log),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Download LogHub HDFS_v1 dataset from Zenodo.")
    parser.add_argument("--url", default=DEFAULT_ZENODO_URL)
    parser.add_argument(
        "--mode",
        choices=["subset", "full", "complete-blocks", "full-timeline"],
        default="subset",
    )
    parser.add_argument("--max-lines", type=int, default=250_000)
    parser.add_argument("--num-blocks", type=int, default=50_000)
    parser.add_argument("--stride", type=int, default=8)
    parser.add_argument("--raw-dir", default="data/raw/hdfs_v1")
    parser.add_argument("--sample-dir", default="data/sample")
    parser.add_argument("--also-create-sample", action="store_true")
    parser.add_argument("--sample-lines", type=int, default=15_000)
    args = parser.parse_args()

    raw_dir = Path(args.raw_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)
    max_lines = None if args.mode == "full" else args.max_lines

    session = requests.Session()
    session.headers.update({"User-Agent": "BugSentinel-DatasetDownloader/1.0"})

    if args.mode == "full-timeline":
        info = _build_full_timeline_subset(
            session=session,
            url=args.url,
            raw_dir=raw_dir,
            stride=args.stride,
        )
        manifest = {
            "source_url": args.url,
            "dataset": f"LogHub HDFS_v1 (full 38.7h timeline, stride={args.stride})",
            "downloaded_at_utc": datetime.now(timezone.utc).isoformat(),
            "mode": args.mode,
            **info,
        }
        manifest_path = raw_dir / "full_timeline_manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"Manifest saved to {manifest_path}")
        return 0

    if args.mode == "complete-blocks":
        info = _build_complete_blocks_subset(
            session=session,
            url=args.url,
            raw_dir=raw_dir,
            num_blocks=args.num_blocks,
        )
        manifest = {
            "source_url": args.url,
            "dataset": "LogHub HDFS_v1 (complete block lifecycles)",
            "downloaded_at_utc": datetime.now(timezone.utc).isoformat(),
            "mode": args.mode,
            **info,
        }
        manifest_path = raw_dir / "complete_blocks_manifest.json"
        manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
        print(f"Manifest saved to {manifest_path}")
        return 0

    log_filename = "HDFS.log" if args.mode == "full" else "HDFS_subset.log"
    log_path = raw_dir / log_filename
    labels_path = raw_dir / "anomaly_label.csv"
    templates_path = raw_dir / "HDFS.log_templates.csv"

    line_counts: dict[str, int] = {}
    used_method = "http_range"

    if args.mode == "subset":
        try:
            print(f"Inspecting remote archive: {args.url}")
            total_size, entries = _read_zip_central_directory(session, args.url)
            print(f"Archive size: {total_size / (1024 * 1024):.2f} MiB ({len(entries)} entries)")

            print("Downloading preprocessed/HDFS.log_templates.csv ...")
            line_counts[templates_path.name] = _download_zip_member(
                session, args.url, entries["preprocessed/HDFS.log_templates.csv"], templates_path
            )

            print("Downloading preprocessed/anomaly_label.csv ...")
            line_counts[labels_path.name] = _download_zip_member(
                session, args.url, entries["preprocessed/anomaly_label.csv"], labels_path
            )

            print(f"Streaming first {max_lines:,} lines of HDFS.log -> {log_path} ...")
            line_counts[log_path.name] = _download_zip_member(
                session,
                args.url,
                entries["HDFS.log"],
                log_path,
                max_lines=max_lines,
            )
        except Exception as exc:  # noqa: BLE001
            print(f"[WARN] HTTP Range streaming failed ({exc}). Falling back to full ZIP download.")
            used_method = "full_zip_fallback"
            line_counts = _download_full_and_extract(session, args.url, raw_dir, max_lines=max_lines)
    else:
        used_method = "full_zip"
        line_counts = _download_full_and_extract(session, args.url, raw_dir, max_lines=None)

    manifest: dict[str, Any] = {
        "source_url": args.url,
        "dataset": "LogHub HDFS_v1",
        "downloaded_at_utc": datetime.now(timezone.utc).isoformat(),
        "mode": args.mode,
        "download_method": used_method,
        "max_lines_requested": max_lines,
        "files": {
            p.name: {
                "size_bytes": p.stat().st_size,
                "lines": line_counts.get(p.name),
                "sha256": _sha256_file(p),
            }
            for p in (log_path, labels_path, templates_path)
            if p.exists()
        },
    }

    if args.also_create_sample:
        sample_info = create_sample_dataset(
            subset_log=log_path,
            labels_csv=labels_path,
            templates_csv=templates_path,
            sample_dir=Path(args.sample_dir),
            sample_lines=args.sample_lines,
        )
        manifest["sample"] = sample_info
        print(
            f"Created sample dataset: {sample_info['sample_lines']:,} lines, "
            f"{sample_info['sample_blocks_matched']:,} blocks, "
            f"labels={sample_info['sample_label_counts']}, "
            f"size={sample_info['sample_log_bytes'] / 1024:.1f} KiB"
        )

    manifest_path = raw_dir / "download_manifest.json"
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding="utf-8")
    print(f"Manifest saved to {manifest_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
