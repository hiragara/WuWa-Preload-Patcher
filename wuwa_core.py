# -*- coding: utf-8 -*-
"""
Patch engine for WuWa Patcher: applies a Wuthering Waves (KuroGames launcher) preload
offline using the launcher's own hpatchz.exe.

Target version = OriginResource.json of every pack. Each target file comes from:
  1) dstFiles of a krpdiff group  -> built with hpatchz
  2) a full file from the preload  -> taken as is
  3) anything else                 -> unchanged file from the installed game
"""
import hashlib
import json
import os
import shutil
import subprocess
import sys
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

BUF = 8 * 1024 * 1024
STATE_NAME = ".preload_apply_state.json"
NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0


class Cancelled(Exception):
    pass


class PatchError(Exception):
    pass


# ------------------------------------------------------------------ helpers
def load_json(p):
    with open(p, "r", encoding="utf-8") as f:
        return json.load(f)


def save_json(p, data, compact=False):
    p = Path(p)
    tmp = p.with_name(p.name + ".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        if compact:
            json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, p)


def gb(n):
    return f"{n / 1024 ** 3:.2f} GB"


def rel(p):
    return Path(*p.split("/"))


def free_space(path):
    p = Path(path)
    while not p.exists() and p != p.parent:
        p = p.parent
    return shutil.disk_usage(p).free


def dir_size(path):
    total = 0
    for root, _, files in os.walk(path):
        for n in files:
            try:
                total += os.path.getsize(os.path.join(root, n))
            except OSError:
                pass
    return total


def find_launcher_hpatchz(game):
    """Kuro launcher ships its own hpatchz.exe in <launcher>/<version>/hpatchz.exe."""
    try:
        cands = list(Path(game).parent.glob("*/hpatchz.exe"))
    except OSError:
        return None
    if not cands:
        return None
    cands.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    return str(cands[0])


# ------------------------------------------------------------------ options
@dataclass
class Options:
    game: str
    preload: str
    hpatchz: str
    mode: str = "inplace"          # inplace | tree
    out: str = ""
    backup: bool = True
    hardlinks: bool = True
    check_downloads: bool = False
    assemble_chunks: bool = True
    verify_src: bool = False
    verify_dst: bool = True
    full_verify: bool = False
    force: bool = False


# ------------------------------------------------------------------ model
class Pack:
    def __init__(self, root, name):
        self.name = name
        self.root = Path(root)
        gr = load_json(self.root / "gameResources.json")
        self.resources = gr.get("resource", [])
        self.groups = gr.get("groupInfos", [])
        self.delete = gr.get("deleteFiles", [])
        self.apply_types = gr.get("applyTypes", [])
        self.origin = load_json(self.root / "OriginResource.json")["resource"]

    @property
    def full_files(self):
        return [r for r in self.resources if not r["dest"].endswith(".krpdiff")]


@dataclass
class PreloadInfo:
    installed: str = "?"
    version: str = "?"
    packs: list = field(default_factory=list)
    complete: object = None
    groups: int = 0
    patched_bytes: int = 0
    full_bytes: int = 0
    download_bytes: int = 0
    files: int = 0
    deletes: int = 0
    error: str = ""


def read_installed_version(game):
    p = Path(game) / "launcherDownloadConfig.json"
    if not p.is_file():
        return "?"
    cfg = load_json(p)
    for b in (cfg.get("bundles") or {}).values():
        if b.get("version"):
            return b["version"]
    return cfg.get("version", "?")


def load_preload(game, preload_dir):
    pd = Path(preload_dir)
    cfg = load_json(pd / "launcherDownloadConfig.json")
    ver = cfg["version"]
    packs = []
    for name, st in (cfg.get("packStates") or {}).items():
        cache = (st or {}).get("cacheDirName") or ver
        packs.append(Pack(pd / name / cache, name))
    bs = cfg.get("bundleStates") or {}
    complete = all(b.get("isPreDownloadComplete") for b in bs.values()) if bs else None
    return ver, packs, complete


def inspect(game, preload_dir):
    info = PreloadInfo()
    try:
        info.installed = read_installed_version(game)
        ver, packs, complete = load_preload(game, preload_dir)
        info.version, info.complete = ver, complete
        info.packs = [p.name for p in packs]
        for p in packs:
            info.groups += len(p.groups)
            info.patched_bytes += sum(d["size"] for g in p.groups for d in g["dstFiles"])
            info.full_bytes += sum(r["size"] for r in p.full_files)
            info.download_bytes += sum(r["size"] for r in p.resources)
            info.files += len(p.origin)
            info.deletes += len(p.delete)
    except Exception as e:  # noqa
        info.error = str(e)
    return info


# ------------------------------------------------------------------ engine
class Engine:
    """
    log(level, text)   level: head | info | ok | warn | err | dim
    progress(dict)     keys: stage, index, total, name, done, size, overall (0..1), speed
    """

    def __init__(self, log, progress, cancel_event: threading.Event):
        self.log = log
        self.progress = progress
        self.cancel = cancel_event
        self._proc = None

    # -------------------------------------------------- small utils
    def check_cancel(self):
        if self.cancel.is_set():
            raise Cancelled()

    def md5_file(self, p, label=None, size=None):
        h = hashlib.md5()
        size = size or os.path.getsize(p)
        done, t0, last = 0, time.time(), 0
        with open(p, "rb") as f:
            while True:
                self.check_cancel()
                b = f.read(BUF)
                if not b:
                    break
                h.update(b)
                done += len(b)
                if label and size > 256 * 1024 ** 2 and time.time() - last > 0.25:
                    last = time.time()
                    self.progress({"stage": "verify", "name": label, "done": done, "size": size,
                                   "speed": done / max(time.time() - t0, 1e-3)})
        return h.hexdigest()

    def link_or_copy(self, src, dst, hardlink):
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst.exists() or dst.is_symlink():
            dst.unlink()
        if hardlink:
            try:
                os.link(src, dst)
                return "link"
            except OSError as e:
                self.log("warn", f"hardlink failed ({e}), copying instead")
        shutil.copy2(src, dst)
        return "copy"

    # -------------------------------------------------- preflight
    def ensure_download(self, pack, r, opt):
        path = pack.root / rel(r["dest"])
        if path.is_file() and path.stat().st_size == r["size"]:
            if opt.check_downloads and self.md5_file(path, r["dest"]) != r["md5"]:
                return f"md5 mismatch: {r['dest']}"
            return None
        chunks_dir = path.with_name(path.name + "_Chunks")
        infos = r.get("chunkInfos") or []
        if not opt.assemble_chunks or not chunks_dir.is_dir() or not infos:
            return f"not downloaded: {r['dest']}"
        parts = []
        for i, ci in enumerate(infos):
            cp = chunks_dir / f"chunk_{i}"
            if not cp.is_file() or cp.stat().st_size != ci["end"] - ci["start"] + 1:
                return f"incomplete (chunk_{i}): {r['dest']}"
            parts.append((cp, ci))
        self.log("info", f"assembling from chunks: {r['dest']}")
        part = path.with_name(path.name + ".part")
        h = hashlib.md5()
        with open(part, "wb") as out:
            for cp, ci in parts:
                self.check_cancel()
                ch = hashlib.md5()
                with open(cp, "rb") as f:
                    while True:
                        b = f.read(BUF)
                        if not b:
                            break
                        ch.update(b)
                        h.update(b)
                        out.write(b)
                if ch.hexdigest() != ci["md5"]:
                    out.close()
                    part.unlink()
                    return f"bad chunk {cp.name}: {r['dest']}"
        if h.hexdigest() != r["md5"]:
            part.unlink()
            return f"md5 mismatch after assembly: {r['dest']}"
        os.replace(part, path)
        return None

    def preflight(self, packs, opt):
        self.log("head", "Checking preload files")
        problems, total = [], 0
        for p in packs:
            if p.apply_types and p.apply_types != ["group"]:
                self.log("warn", f"pack {p.name}: applyTypes={p.apply_types}, expected 'group'")
            for r in p.resources:
                self.check_cancel()
                total += r["size"]
                err = self.ensure_download(p, r, opt)
                if err:
                    problems.append(f"[{p.name}] {err}")
        self.log("info", f"preload files: {sum(len(p.resources) for p in packs)}, {gb(total)}")
        return problems

    # -------------------------------------------------- hpatchz
    @staticmethod
    def diff_kind(diff_path):
        with open(diff_path, "rb") as f:
            head = f.read(16)
        if head.startswith(b"HDIFF19"):
            return "dir", head
        if head.startswith(b"HDIFF"):
            return "file", head
        return "unknown", head

    def run_hpatchz(self, hpatchz, old, diff, new, watch, expected, label, base_done, grand_total):
        cmd = [hpatchz, "-f", str(old), str(diff), str(new)]
        out_lines = []
        self._proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                      creationflags=NO_WINDOW)

        def reader():
            for line in self._proc.stdout:
                out_lines.append(line.decode("utf-8", "replace"))

        th = threading.Thread(target=reader, daemon=True)
        th.start()
        t0 = time.time()
        while self._proc.poll() is None:
            if self.cancel.is_set():
                self._proc.kill()
                self._proc.wait()
                raise Cancelled()
            time.sleep(0.3)
            w = Path(watch)
            done = dir_size(w) if w.is_dir() else (w.stat().st_size if w.is_file() else 0)
            done = min(done, expected)
            self.progress({"stage": "patch", "name": label, "done": done, "size": expected,
                           "speed": done / max(time.time() - t0, 1e-3),
                           "overall": (base_done + done) / max(grand_total, 1)})
        th.join(timeout=2)
        rc = self._proc.returncode
        self._proc = None
        if rc != 0:
            raise PatchError(f"hpatchz returned {rc}:\n{''.join(out_lines)[-3000:]}")
        return time.time() - t0

    def patch_group(self, pack, g, src_root, work_root, opt, base_done, grand_total):
        diff = pack.root / g["dest"]
        kind, head = self.diff_kind(diff)
        work = work_root / f"{pack.name}__{Path(g['dest']).stem}"
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)

        for s in g["srcFiles"]:
            sp = src_root / rel(s["dest"])
            if not sp.is_file():
                raise PatchError(f"source file missing: {s['dest']}")
            if sp.stat().st_size != s["size"]:
                raise PatchError(f"source file has wrong size (already patched or modified): {s['dest']}")
            if opt.verify_src and self.md5_file(sp, s["dest"]) != s["md5"]:
                raise PatchError(f"source md5 mismatch: {s['dest']}")

        expected = sum(d["size"] for d in g["dstFiles"])
        label = ", ".join(Path(d["dest"]).name for d in g["dstFiles"][:2])
        if len(g["dstFiles"]) > 2:
            label += f" +{len(g['dstFiles']) - 2}"
        new = work / "new"
        if kind == "dir":
            old = work / "old"
            for s in g["srcFiles"]:
                self.link_or_copy(src_root / rel(s["dest"]), old / rel(s["dest"]), True)
            dt = self.run_hpatchz(opt.hpatchz, old, diff, new, new, expected, label, base_done, grand_total)
        elif kind == "file":
            if len(g["srcFiles"]) != 1 or len(g["dstFiles"]) != 1:
                raise PatchError("single-file diff but the group has several files")
            old = src_root / rel(g["srcFiles"][0]["dest"])
            out_file = new / rel(g["dstFiles"][0]["dest"])
            out_file.parent.mkdir(parents=True, exist_ok=True)
            dt = self.run_hpatchz(opt.hpatchz, old, diff, out_file, out_file, expected, label,
                                  base_done, grand_total)
        else:
            raise PatchError(f"unknown krpdiff format, header: {head.hex()}")

        produced, by_name = {}, None
        for d in g["dstFiles"]:
            fp = new / rel(d["dest"])
            if not fp.is_file():
                if by_name is None:
                    by_name = {}
                    for q in new.rglob("*"):
                        if q.is_file():
                            by_name.setdefault(q.name, []).append(q)
                c = by_name.get(Path(d["dest"]).name, [])
                if len(c) != 1:
                    raise PatchError(f"hpatchz did not produce {d['dest']}")
                fp = c[0]
            if fp.stat().st_size != d["size"]:
                raise PatchError(f"result size mismatch: {d['dest']}")
            if opt.verify_dst and self.md5_file(fp, Path(d["dest"]).name, d["size"]) != d["md5"]:
                raise PatchError(f"result md5 mismatch: {d['dest']}")
            produced[d["dest"]] = fp
        self.log("ok", f"done · {kind}-diff · {gb(expected)} · {dt:.0f}s")
        return produced, work

    # -------------------------------------------------- shared
    @staticmethod
    def target_manifest(packs):
        m = {}
        for p in packs:
            for r in p.origin:
                m[r["dest"]] = (p, r)
        return m

    def check_space(self, path, need, what):
        free = free_space(path)
        if free < need:
            raise PatchError(f"not enough disk space for {what}: need ~{gb(need)}, free {gb(free)}")

    def verify_tree(self, root, manifest, full):
        self.log("head", f"Verifying result ({'md5' if full else 'sizes'})")
        bad = []
        for i, (dest, (p, r)) in enumerate(manifest.items()):
            self.check_cancel()
            f = root / rel(dest)
            if not f.is_file() or f.stat().st_size != r["size"]:
                bad.append(dest)
            elif full and self.md5_file(f, Path(dest).name, r["size"]) != r["md5"]:
                bad.append(dest)
            if i % 25 == 0:
                self.progress({"stage": "verify", "name": f"{i + 1}/{len(manifest)} files",
                               "done": i + 1, "size": len(manifest)})
        if bad:
            raise PatchError(f"{len(bad)} files failed verification, e.g.: {bad[:5]}")
        self.log("ok", f"all {len(manifest)} files are in place")

    @staticmethod
    def write_local_resources(path, manifest):
        save_json(path, {"resource": [{"dest": d, "size": r["size"], "md5": r["md5"],
                                       "fromFolder": None, "chunkInfos": None}
                                      for d, (p, r) in manifest.items()]}, compact=True)

    # -------------------------------------------------- entry points
    def prepare(self, opt, dry_run=False):
        game = Path(opt.game)
        ver, packs, complete = load_preload(game, opt.preload)
        installed = read_installed_version(game)
        self.log("head", f"Wuthering Waves {installed} → {ver}")
        self.log("info", f"game: {game}")
        self.log("info", f"preload: {opt.preload}  ·  packs: {', '.join(p.name for p in packs)}")
        if complete is False:
            self.log("warn", "launcher reports isPreDownloadComplete = false")
        problems = self.preflight(packs, opt)
        manifest = self.target_manifest(packs)
        changed = sum(d["size"] for p in packs for g in p.groups for d in g["dstFiles"])
        self.log("info", f"files in {ver}: {len(manifest)}  ·  built from krpdiff: {gb(changed)}  ·  "
                         f"groups: {sum(len(p.groups) for p in packs)}  ·  "
                         f"to delete: {sum(len(p.delete) for p in packs)}")
        if problems:
            self.log("err", f"preload is not ready ({len(problems)} files):")
            for x in problems[:25]:
                self.log("dim", "  " + x)
            if len(problems) > 25:
                self.log("dim", f"  ... and {len(problems) - 25} more")
            if not opt.force and not dry_run:
                raise PatchError("wait until the launcher finishes the preload "
                                 "(or enable 'Ignore incomplete preload')")
        elif dry_run:
            self.log("ok", "preload is complete, ready to patch")
        return game, ver, packs, installed

    def dry_run(self, opt):
        self.prepare(opt, dry_run=True)

    def run(self, opt):
        if not Path(opt.hpatchz).is_file():
            raise PatchError(f"patcher not found: {opt.hpatchz}")
        game, ver, packs, installed = self.prepare(opt)
        if opt.mode == "tree":
            out = Path(opt.out) if opt.out else game.with_name(f"{game.name} {ver}")
            self.run_tree(game, out, packs, ver, opt)
        else:
            self.run_inplace(game, packs, ver, installed, opt)

    # -------------------------------------------------- tree
    def run_tree(self, game, out, packs, ver, opt):
        out.mkdir(parents=True, exist_ok=True)
        work_root = out / ".patch_tmp"
        state = State(out / STATE_NAME)
        manifest = self.target_manifest(packs)
        dst_owner = {d["dest"] for p in packs for g in p.groups for d in g["dstFiles"]}
        full_src = {r["dest"]: p for p in packs for r in p.full_files}

        groups = [(p, g) for p in packs for g in p.groups]
        grand = sum(d["size"] for p, g in groups for d in g["dstFiles"])
        done_bytes = 0
        self.log("head", f"Patching {len(groups)} groups → {out}")
        for i, (p, g) in enumerate(groups, 1):
            self.check_cancel()
            key = f"{p.name}/{g['dest']}"
            gsize = sum(d["size"] for d in g["dstFiles"])
            self.log("info", f"[{i}/{len(groups)}] {key}")
            self.progress({"stage": "group", "index": i, "total": len(groups),
                           "overall": done_bytes / max(grand, 1)})
            if state.done(key) and all((out / rel(d["dest"])).is_file() and
                                       (out / rel(d["dest"])).stat().st_size == d["size"]
                                       for d in g["dstFiles"]):
                self.log("dim", "already done")
                done_bytes += gsize
                continue
            self.check_space(out, gsize + 512 * 1024 ** 2, key)
            produced, work = self.patch_group(p, g, game, work_root, opt, done_bytes, grand)
            for dest, fp in produced.items():
                t = out / rel(dest)
                t.parent.mkdir(parents=True, exist_ok=True)
                os.replace(fp, t)
            shutil.rmtree(work, ignore_errors=True)
            state.mark(key)
            done_bytes += gsize

        self.log("head", "Linking preload files and unchanged files")
        n_link = n_copy = 0
        for dest, (p, r) in manifest.items():
            self.check_cancel()
            if dest in dst_owner:
                continue
            t = out / rel(dest)
            src = (full_src[dest].root if dest in full_src else game) / rel(dest)
            if not src.is_file():
                raise PatchError(f"no source for {dest}: {src}")
            if t.is_file() and t.stat().st_size == r["size"]:
                continue
            if src.stat().st_size != r["size"]:
                raise PatchError(f"size differs from the {ver} manifest: {dest}")
            how = self.link_or_copy(src, t, opt.hardlinks)
            n_link += how == "link"
            n_copy += how == "copy"
        self.log("info", f"hardlinks: {n_link}, copies: {n_copy}")

        shutil.rmtree(work_root, ignore_errors=True)
        self.verify_tree(out, manifest, opt.full_verify)
        self.write_local_resources(out / "LocalGameResources.json", manifest)
        (out / "PRELOAD_VERSION.txt").write_text(ver, encoding="utf-8")
        self.progress({"stage": "done", "overall": 1.0})
        self.log("ok", f"Finished: {out} is now {ver}")

    # -------------------------------------------------- in-place
    def run_inplace(self, game, packs, ver, from_ver, opt):
        local_cfg_p = game / "launcherDownloadConfig.json"
        local_cfg = load_json(local_cfg_p)
        self.log("head", f"In-place patch {from_ver} → {ver}")

        bdir = game / f"_preload_backup_{from_ver}_to_{ver}" if opt.backup else None
        work_root = game / ".patch_tmp"
        state = State(game / STATE_NAME)
        if bdir:
            bdir.mkdir(exist_ok=True)
            state.backup_log = bdir / "backup_log.json"
            state.meta = {"from": from_ver, "to": ver}
            state.save()
            for name in ["LocalGameResources.json", "launcherDownloadConfig.json"]:
                if not (bdir / name).exists() and (game / name).exists():
                    shutil.copy2(game / name, bdir / name)
            cfgdir = game / "launcherDownloadConfig"
            if cfgdir.is_dir() and not (bdir / "launcherDownloadConfig").exists():
                shutil.copytree(cfgdir, bdir / "launcherDownloadConfig")
            self.log("info", f"backup: {bdir}")

        def put(dest, src_path, move):
            t = game / rel(dest)
            existed = t.exists()
            if existed and bdir is not None:
                b = bdir / rel(dest)
                if not b.exists():
                    b.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(t, b)
                    state.data["replaced"].append(dest)
            if not existed:
                state.data["added"].append(dest)
            t.parent.mkdir(parents=True, exist_ok=True)
            if move:
                if t.exists():
                    t.unlink()
                os.replace(src_path, t)
            else:
                self.link_or_copy(src_path, t, opt.hardlinks)

        groups = [(p, g) for p in packs for g in p.groups]
        grand = sum(d["size"] for p, g in groups for d in g["dstFiles"])
        done_bytes = 0
        self.log("head", f"Patching {len(groups)} groups")
        for i, (p, g) in enumerate(groups, 1):
            self.check_cancel()
            key = f"{p.name}/{g['dest']}"
            gsize = sum(d["size"] for d in g["dstFiles"])
            self.log("info", f"[{i}/{len(groups)}] {key}")
            self.progress({"stage": "group", "index": i, "total": len(groups),
                           "overall": done_bytes / max(grand, 1)})
            if state.done(key):
                self.log("dim", "already done")
                done_bytes += gsize
                continue
            self.check_space(game, gsize + 512 * 1024 ** 2, key)
            produced, work = self.patch_group(p, g, game, work_root, opt, done_bytes, grand)
            for dest, fp in produced.items():
                put(dest, fp, move=True)
            shutil.rmtree(work, ignore_errors=True)
            state.mark(key)
            done_bytes += gsize

        self.log("head", "Placing full files from the preload")
        for p in packs:
            for r in p.full_files:
                self.check_cancel()
                key = f"{p.name}/full/{r['dest']}"
                if state.done(key):
                    continue
                put(r["dest"], p.root / rel(r["dest"]), move=False)
                state.mark(key)
                self.log("dim", r["dest"])

        self.log("head", "Removing obsolete files")
        n = 0
        for p in packs:
            for dest in p.delete:
                t = game / rel(dest)
                if not t.exists():
                    continue
                if bdir is not None:
                    b = bdir / rel(dest)
                    b.parent.mkdir(parents=True, exist_ok=True)
                    os.replace(t, b)
                    state.data["replaced"].append(dest)
                else:
                    t.unlink()
                n += 1
        state.save()
        self.log("info", f"removed: {n}")

        manifest = self.target_manifest(packs)
        self.verify_tree(game, manifest, opt.full_verify)

        self.log("head", "Updating launcher config")
        self.write_local_resources(game / "LocalGameResources.json", manifest)
        for b in (local_cfg.get("bundles") or {}).values():
            b["version"] = ver
        save_json(local_cfg_p, local_cfg, compact=True)
        for p in packs:
            pc = game / "launcherDownloadConfig" / f"{p.name}.json"
            if pc.is_file():
                d = load_json(pc)
                d["version"] = ver
                save_json(pc, d, compact=True)

        shutil.rmtree(work_root, ignore_errors=True)
        state.save()
        (game / STATE_NAME).unlink(missing_ok=True)
        self.progress({"stage": "done", "overall": 1.0})
        self.log("ok", f"Finished: game is now {ver}" + (f" · backup in {bdir.name}" if bdir else ""))

    # -------------------------------------------------- restore
    def restore(self, game):
        game = Path(game)
        cands = sorted(game.glob("_preload_backup_*"))
        if not cands:
            raise PatchError("no backup found in the game folder")
        bdir = cands[-1]
        blog = load_json(bdir / "backup_log.json")
        self.log("head", f"Restoring {blog.get('to', '?')} → {blog.get('from', '?')} from {bdir.name}")
        for dest in blog["added"]:
            t = game / rel(dest)
            if t.exists():
                t.unlink()
            d = t.parent
            while d != game and d.is_dir() and not any(d.iterdir()):
                d.rmdir()
                d = d.parent
        for i, dest in enumerate(blog["replaced"]):
            self.check_cancel()
            b = bdir / rel(dest)
            if b.exists():
                t = game / rel(dest)
                t.parent.mkdir(parents=True, exist_ok=True)
                if t.exists():
                    t.unlink()
                os.replace(b, t)
            self.progress({"stage": "restore", "done": i + 1, "size": len(blog["replaced"])})
        for name in ["LocalGameResources.json", "launcherDownloadConfig.json"]:
            if (bdir / name).exists():
                shutil.copy2(bdir / name, game / name)
        if (bdir / "launcherDownloadConfig").is_dir():
            shutil.copytree(bdir / "launcherDownloadConfig", game / "launcherDownloadConfig", dirs_exist_ok=True)
        shutil.rmtree(bdir)
        (game / STATE_NAME).unlink(missing_ok=True)
        shutil.rmtree(game / ".patch_tmp", ignore_errors=True)
        self.progress({"stage": "done", "overall": 1.0})
        self.log("ok", f"Restored: game is back to {blog.get('from', '?')}")


class State:
    def __init__(self, path):
        self.path = path
        self.data = load_json(path) if path.is_file() else {"groups_done": [], "replaced": [], "added": []}
        self.backup_log = None
        self.meta = {}

    def save(self):
        save_json(self.path, self.data)
        if self.backup_log is not None:
            save_json(self.backup_log, {**self.meta, "replaced": self.data["replaced"],
                                        "added": self.data["added"]})

    def done(self, key):
        return key in self.data["groups_done"]

    def mark(self, key):
        self.data["groups_done"].append(key)
        self.save()
