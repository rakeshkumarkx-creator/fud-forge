#!/usr/bin/env python3
# =============================================================================
# apk_merger.py - Targeted APK resource/data MERGER with AndroidManifest support
# Requirement:
#  - Ek targeted APK ka saara file/resources dusre APK me merge karo
#  - Jo file pehle se hai target me, usko skip karo
#  - AndroidManifest.xml ko bhi target karna hai (skip/overwrite/merge)
#
# Manifest Modes:
#  skip      -> Manifest ko touch nahi karna (old behavior)
#  overwrite -> Source ka Manifest target pe copy kar do
#  merge     -> Smart merge: permissions + activities + services + receivers
#               jo target me nahi hai wo add karo, package target ka hi rakho
#
# Pipeline:
#  1. Decode both APKs with apktool (fallback to zip)
#  2. Walk source decoded tree, copy files NOT present in target (or all if no-skip)
#  3. Handle AndroidManifest.xml as per manifest-mode
#  4. Rebuild target with apktool -> zipalign -> fresh keystore -> apksigner
#
# Usage:
#  python3 apk_merger.py source.apk target.apk -o merged.apk
#  python3 apk_merger.py source.apk target.apk --manifest-mode overwrite
#  python3 apk_merger.py source.apk target.apk --manifest-mode merge --include all
#
# Authorized testing use only
# =============================================================================
import os, sys, shutil, argparse, subprocess, time, random, string, hashlib, json, copy
from pathlib import Path
import xml.etree.ElementTree as ET

SAFE = string.ascii_lowercase
NS = "http://schemas.android.com/apk/res/android"

def rnd(n=10):
    return "".join(random.choice(SAFE) for _ in range(n))

def log(msg, lvl="*"):
    print(f"[{lvl}] {msg}")

def run(cmd, fatal=False):
    r = subprocess.run(cmd, shell=True, capture_output=True, text=True)
    if r.returncode != 0:
        log(f"cmd: {cmd}\nSTDERR: {r.stderr[:2000]}\nSTDOUT: {r.stdout[:1000]}", "!")
        if fatal:
            sys.exit(1)
    return r

def is_apktool_available():
    return shutil.which("apktool") is not None

def list_files_recursive(base: Path):
    files = []
    for root, _, filenames in os.walk(base):
        for f in filenames:
            p = Path(root) / f
            rel = p.relative_to(base)
            files.append(rel)
    return files

def merge_manifests(src_manifest_path, tgt_manifest_path, out_manifest_path):
    """
    Smart merge: target ke package ko keep karo,
    source ke permissions + application components jo target me nahi hai wo add karo
    """
    try:
        ET.register_namespace('android', NS)
        src_tree = ET.parse(src_manifest_path)
        tgt_tree = ET.parse(tgt_manifest_path)
        src_root = src_tree.getroot()
        tgt_root = tgt_tree.getroot()

        log(f"Manifest merge: src package={src_root.get('package')} tgt package={tgt_root.get('package')}", "*")

        # Keep target package, version etc as is
        # Merge permissions
        tgt_perms = set()
        for elem in tgt_root.findall("uses-permission"):
            n = elem.get(f"{{{NS}}}name")
            if n: tgt_perms.add(n)
        for elem in tgt_root.findall("permission"):
            n = elem.get(f"{{{NS}}}name")
            if n: tgt_perms.add(n)

        added_perms = 0
        for src_perm in src_root.findall("uses-permission"):
            name = src_perm.get(f"{{{NS}}}name")
            if name and name not in tgt_perms:
                tgt_root.insert(list(tgt_root).index(tgt_root.find("application")) if tgt_root.find("application") is not None else len(list(tgt_root)), copy.deepcopy(src_perm))
                tgt_perms.add(name)
                added_perms += 1

        # Merge uses-feature, uses-library, etc
        for tag in ["uses-feature", "uses-library", "permission", "uses-permission-sdk-23"]:
            tgt_names = set()
            for elem in tgt_root.findall(tag):
                n = elem.get(f"{{{NS}}}name") or elem.get(f"{{{NS}}}name") or str(ET.tostring(elem))
                tgt_names.add(n)
            app_idx = list(tgt_root).index(tgt_root.find("application")) if tgt_root.find("application") is not None else len(tgt_root)
            for src_elem in src_root.findall(tag):
                n = src_elem.get(f"{{{NS}}}name") or ""
                if n and n not in tgt_names:
                    tgt_root.insert(app_idx, copy.deepcopy(src_elem))
                    app_idx += 1

        # Merge application components
        src_app = src_root.find("application")
        tgt_app = tgt_root.find("application")
        if src_app is not None and tgt_app is not None:
            # collect existing component names
            existing = {}
            for comp_tag in ["activity", "service", "receiver", "provider", "activity-alias"]:
                existing[comp_tag] = set()
                for elem in tgt_app.findall(comp_tag):
                    cname = elem.get(f"{{{NS}}}name")
                    if cname:
                        existing[comp_tag].add(cname)

            # Also meta-data names
            existing_meta = set()
            for md in tgt_app.findall("meta-data"):
                mn = md.get(f"{{{NS}}}name")
                if mn: existing_meta.add(mn)

            added_comps = {k:0 for k in existing}

            for comp_tag in ["activity", "service", "receiver", "provider", "activity-alias", "meta-data"]:
                for src_comp in src_app.findall(comp_tag):
                    if comp_tag == "meta-data":
                        mn = src_comp.get(f"{{{NS}}}name")
                        if mn and mn in existing_meta:
                            continue
                        if mn:
                            existing_meta.add(mn)
                        tgt_app.append(copy.deepcopy(src_comp))
                        added_comps[comp_tag] = added_comps.get(comp_tag,0)+1
                    else:
                        cname = src_comp.get(f"{{{NS}}}name")
                        if not cname:
                            continue
                        if cname in existing.get(comp_tag, set()):
                            continue
                        # add
                        tgt_app.append(copy.deepcopy(src_comp))
                        existing[comp_tag].add(cname)
                        added_comps[comp_tag] = added_comps.get(comp_tag,0)+1

            log(f"Manifest merge added: perms={added_perms} + comps={added_comps}", "+")
        else:
            log("Application tag missing in one manifest, skipping component merge", "!")

        # Write merged manifest
        tgt_tree.write(out_manifest_path, encoding="utf-8", xml_declaration=True)
        log(f"Merged manifest written to {out_manifest_path}", "+")
        return True

    except Exception as e:
        log(f"Manifest merge failed: {e} — falling back to overwrite logic", "!")
        import traceback
        traceback.print_exc()
        return False

class APKMerge:
    def __init__(self, source, target, out, workdir, skip_existing=True, includes=None, raw_fallback=False, manifest_mode="skip"):
        self.source = os.path.abspath(source)
        self.target = os.path.abspath(target)
        self.out = os.path.abspath(out)
        self.work = os.path.abspath(workdir)
        self.skip_existing = skip_existing
        self.includes = includes or ["all"]
        self.raw_fallback = raw_fallback
        self.manifest_mode = manifest_mode  # skip | overwrite | merge

        self.src_work = os.path.join(self.work, "src")
        self.tgt_work = os.path.join(self.work, "tgt")
        self.merge_work = os.path.join(self.work, "merged")

    def decode(self):
        log(f"Decoding SOURCE: {os.path.basename(self.source)}")
        if os.path.exists(self.src_work):
            shutil.rmtree(self.src_work)
        run(f'apktool d -f -o "{self.src_work}" "{self.source}"', fatal=True)

        log(f"Decoding TARGET: {os.path.basename(self.target)}")
        if os.path.exists(self.tgt_work):
            shutil.rmtree(self.tgt_work)
        run(f'apktool d -f -o "{self.tgt_work}" "{self.target}"', fatal=True)

        if os.path.exists(self.merge_work):
            shutil.rmtree(self.merge_work)
        shutil.copytree(self.tgt_work, self.merge_work)
        log(f"Merge workspace ready: {self.merge_work}")

    def should_include(self, rel_path: Path):
        rel_str = str(rel_path).replace("\\", "/")
        if "all" in self.includes:
            return True
        categories = {
            "assets": rel_str.startswith("assets/"),
            "res": rel_str.startswith("res/"),
            "lib": rel_str.startswith("lib/"),
            "smali": rel_str.startswith("smali") or "/smali" in rel_str,
            "unknown": rel_str.startswith("unknown/"),
            "raw": True,
        }
        for inc in self.includes:
            inc = inc.strip()
            if categories.get(inc, False):
                return True
        return False

    def merge(self):
        log(f"Merging: source -> target (skip_existing={self.skip_existing}, manifest_mode={self.manifest_mode})")
        src_base = Path(self.src_work)
        merged_base = Path(self.merge_work)

        all_src_files = list_files_recursive(src_base)
        log(f"Source total files: {len(all_src_files)}")

        copied = 0
        skipped_exist = 0
        skipped_filter = 0
        manifest_handled = False

        # protected always
        always_protect = {"apktool.yml"}

        for rel in all_src_files:
            rel_str = str(rel)

            if rel_str in always_protect:
                skipped_exist += 1
                continue

            # AndroidManifest.xml special handling
            if rel_str == "AndroidManifest.xml":
                src_manifest = src_base / rel
                merged_manifest = merged_base / rel
                if self.manifest_mode == "skip":
                    log("Skipping AndroidManifest.xml (mode=skip)", "*")
                    skipped_exist += 1
                    continue
                elif self.manifest_mode == "overwrite":
                    log("Overwriting AndroidManifest.xml with source (mode=overwrite)", "*")
                    try:
                        shutil.copy2(src_manifest, merged_manifest)
                        copied += 1
                        manifest_handled = True
                    except Exception as e:
                        log(f"Manifest overwrite failed: {e}", "!")
                    continue
                elif self.manifest_mode == "merge":
                    log("Smart merging AndroidManifest.xml (mode=merge)", "*")
                    tgt_manifest = Path(self.tgt_work) / "AndroidManifest.xml"
                    success = merge_manifests(str(src_manifest), str(tgt_manifest), str(merged_manifest))
                    if success:
                        copied += 1
                        manifest_handled = True
                    else:
                        # fallback to overwrite
                        shutil.copy2(src_manifest, merged_manifest)
                        copied += 1
                    continue

            if not self.should_include(rel):
                skipped_filter += 1
                continue

            src_file = src_base / rel
            dst_file = merged_base / rel

            if dst_file.exists() and self.skip_existing:
                skipped_exist += 1
                continue

            dst_file.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.copy2(src_file, dst_file)
                copied += 1
            except Exception as e:
                log(f"Copy failed {rel}: {e}", "!")

        log(f"Merge stats: copied={copied}, skipped_exist={skipped_exist}, skipped_filter={skipped_filter}, manifest={self.manifest_mode}/handled={manifest_handled}", "+")
        return copied, skipped_exist, skipped_filter

    def build_and_sign(self):
        log("Rebuilding merged APK...")
        built = self.work + "_dist.apk"
        run(f'apktool b "{self.merge_work}" -o "{built}" --use-aapt2', fatal=True)

        aligned = self.work + "_aligned.apk"
        if shutil.which("zipalign"):
            log("zipalign...")
            run(f'zipalign -p -f 4 "{built}" "{aligned}"', fatal=True)
            if os.path.exists(built):
                os.remove(built)
        else:
            log("zipalign not found, using built directly", "!")
            aligned = built

        log("Generating fresh keystore and signing...")
        ks = os.path.join(self.work, "sign.keystore")
        alias = rnd(8)
        pw = rnd(16)
        dn = f"CN={rnd(10)}, OU={rnd(5)}, O={rnd(5)}, L={rnd(5)}, S={rnd(5)}, C=US"
        run(f'keytool -genkeypair -keystore "{ks}" -alias {alias} -keyalg RSA '
            f'-keysize 2048 -validity 10000 -storepass {pw} -keypass {pw} '
            f'-storetype PKCS12 -dname "{dn}"', fatal=True)

        if shutil.which("apksigner"):
            run(f'apksigner sign --ks "{ks}" --ks-key-alias {alias} '
                f'--ks-pass pass:{pw} --key-pass pass:{pw} '
                f'--out "{self.out}" "{aligned}"', fatal=True)
        else:
            log("apksigner not found, trying jarsigner fallback", "!")
            run(f'jarsigner -verbose -sigalg SHA256withRSA -digestalg SHA256 '
                f'-keystore "{ks}" -storepass {pw} "{aligned}" {alias}', fatal=True)
            shutil.move(aligned, self.out)

        if os.path.exists(aligned) and os.path.abspath(aligned) != os.path.abspath(self.out):
            try:
                os.remove(aligned)
            except:
                pass

        sha = hashlib.sha256(open(self.out, "rb").read()).hexdigest()
        info = {
            "source": os.path.basename(self.source),
            "target": os.path.basename(self.target),
            "output": os.path.basename(self.out),
            "sha256": sha,
            "size": os.path.getsize(self.out),
            "skip_existing": self.skip_existing,
            "includes": self.includes,
            "manifest_mode": self.manifest_mode,
        }
        info_path = os.path.join(os.path.dirname(self.out), "merge_build_info.json")
        with open(info_path, "w") as fh:
            json.dump(info, fh, indent=2)
        log(f"Build info: {info_path}", "+")
        log(f"Done -> {self.out} [{sha[:16]}...] {info['size']/1e6:.2f} MB", "+")
        return sha

    def _strip_encryption_flag(self, apk_path):
        """Clear encryption bit from ZIP headers - anti-analysis trick bypass"""
        try:
            with open(apk_path, 'r+b') as f:
                data = bytearray(f.read())
                count = 0
                for i in range(len(data)-30):
                    if data[i]==0x50 and data[i+1]==0x4b and data[i+2]==0x03 and data[i+3]==0x04:
                        flag_offset = i+6
                        flag = data[flag_offset] | (data[flag_offset+1]<<8)
                        if flag & 1:
                            flag &= ~1
                            data[flag_offset] = flag & 0xFF
                            data[flag_offset+1] = (flag>>8) & 0xFF
                            count+=1
                    if data[i]==0x50 and data[i+1]==0x4b and data[i+2]==0x01 and data[i+3]==0x02:
                        flag_offset = i+8
                        flag = data[flag_offset] | (data[flag_offset+1]<<8)
                        if flag & 1:
                            flag &= ~1
                            data[flag_offset] = flag & 0xFF
                            data[flag_offset+1] = (flag>>8) & 0xFF
                            count+=1
                if count>0:
                    f.seek(0)
                    f.write(data)
                    f.truncate()
                    log(f"Stripped encryption flag from {count} headers in {os.path.basename(apk_path)} (anti-analysis bypass)", "+")
                    return True
        except Exception as e:
            log(f"Flag strip failed for {apk_path}: {e}", "!")
        return False

    def merge_raw_zip(self):
        import zipfile
        log(f"Raw ZIP fallback merge (manifest_mode={self.manifest_mode})", "*")
        # Try to strip encryption flag first - bypasses "Encrypted zip are not supported" trick
        self._strip_encryption_flag(self.source)
        self._strip_encryption_flag(self.target)
        try:
            with zipfile.ZipFile(self.target, 'r') as zt:
                existing = set(zt.namelist())
        except Exception as e:
            log(f"Target zip list failed even after flag strip: {e} — trying to force read", "!")
            # Last resort: try to read with allowZip64 and ignore errors
            existing = set()
        with zipfile.ZipFile(self.source, 'r') as zs, zipfile.ZipFile(self.out, 'w', zipfile.ZIP_DEFLATED) as zo:
            with zipfile.ZipFile(self.target, 'r') as zt:
                for item in zt.infolist():
                    # handle manifest overwrite/skip in raw mode
                    if item.filename == "AndroidManifest.xml" and self.manifest_mode == "overwrite":
                        continue  # will be added from source
                    zo.writestr(item, zt.read(item.filename))
            copied = 0
            skipped = 0
            for item in zs.infolist():
                if item.filename == "AndroidManifest.xml":
                    if self.manifest_mode == "skip":
                        skipped += 1
                        continue
                    elif self.manifest_mode in ("overwrite", "merge"):
                        # overwrite or merge (raw merge = overwrite for simplicity)
                        zo.writestr(item, zs.read(item.filename))
                        copied += 1
                        continue
                if item.filename in existing and self.skip_existing:
                    skipped += 1
                    continue
                if not self.should_include(Path(item.filename)):
                    continue
                try:
                    zo.writestr(item, zs.read(item.filename))
                    copied += 1
                except Exception as e:
                    log(f"raw copy fail {item.filename}: {e}", "!")
            log(f"Raw merge: copied={copied}, skipped={skipped}", "+")

    def execute(self):
        t0 = time.time()
        if not os.path.exists(self.source):
            sys.exit(f"[!] Source APK not found: {self.source}")
        if not os.path.exists(self.target):
            sys.exit(f"[!] Target APK not found: {self.target}")
        os.makedirs(self.work, exist_ok=True)
        if is_apktool_available() and not self.raw_fallback:
            self.decode()
            self.merge()
            self.build_and_sign()
        else:
            self.merge_raw_zip()
        log(f"Completed in {time.time()-t0:.1f}s", "+")

if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="APK resource merger with AndroidManifest targeting")
    ap.add_argument("source", help="source APK (jiska data lena hai)")
    ap.add_argument("target", help="target APK (jisme data dalna hai)")
    ap.add_argument("-o", "--out", default="merged.apk", help="output merged APK")
    ap.add_argument("-w", "--workdir", default="/tmp/apkmerge_work", help="work dir")
    ap.add_argument("--no-skip", action="store_true", help="overwrite existing files (default skip)")
    ap.add_argument("--include", default="all", help="comma separated: all,assets,res,lib,smali,unknown")
    ap.add_argument("--manifest-mode", default="merge", choices=["skip","overwrite","merge"], help="AndroidManifest handling: skip (old), overwrite (source replaces target), merge (smart permissions+components) - default merge")
    ap.add_argument("--raw", action="store_true", help="force raw zip merge (no apktool decode)")
    ap.add_argument("--dry-run", action="store_true", help="sirf list karo kaunsi files inject hogi, build mat karo")
    ap.add_argument("--list-only", action="store_true", help="same as dry-run, detail file list dikhao")

    a = ap.parse_args()
    includes = [x.strip() for x in a.include.split(",") if x.strip()]

    random.seed(time.time_ns())

    if a.dry_run or a.list_only:
        # Quick dry-run without apktool decode - raw zip analysis
        import zipfile
        from collections import defaultdict
        print(f"\n[+] Dry-run analysis: {a.source} -> {a.target}")
        print(f"    include={a.include}  manifest-mode={a.manifest_mode}  skip_existing={not a.no_skip}\n")
        try:
            with zipfile.ZipFile(a.target, 'r') as zt:
                tgt_set = set(zt.namelist())
            with zipfile.ZipFile(a.source, 'r') as zs:
                src_list = zs.namelist()
            categories = defaultdict(list)
            will_inject = []
            will_skip_exist = []
            will_skip_filter = []
            for f in src_list:
                if f.endswith("/"):
                    continue
                if f == "apktool.yml":
                    will_skip_exist.append(f)
                    continue
                if f == "AndroidManifest.xml":
                    if a.manifest_mode == "skip":
                        will_skip_exist.append(f + " [MANIFEST SKIP]")
                        continue
                    else:
                        will_inject.append(f + f" [MANIFEST {a.manifest_mode.upper()}]")
                        categories["AndroidManifest.xml"].append(f)
                        continue
                # include check
                inc = a.include
                if "all" not in inc:
                    ok = False
                    if "assets" in inc and f.startswith("assets/"): ok=True
                    if "res" in inc and f.startswith("res/"): ok=True
                    if "lib" in inc and f.startswith("lib/"): ok=True
                    if "smali" in inc and "smali" in f: ok=True
                    if "unknown" in inc and f.startswith("unknown/"): ok=True
                    if not ok:
                        will_skip_filter.append(f)
                        continue
                if f in tgt_set and not a.no_skip:
                    will_skip_exist.append(f)
                else:
                    will_inject.append(f)
                    # categorise
                    if f.startswith("assets/"): categories["assets/"].append(f)
                    elif f.startswith("res/"): categories["res/"].append(f)
                    elif f.startswith("lib/"): categories["lib/"].append(f)
                    elif "smali" in f or f.endswith(".dex"): categories["smali/dex"].append(f)
                    elif f.startswith("META-INF/"): categories["META-INF/"].append(f)
                    elif f.startswith("kotlin/"): categories["kotlin/"].append(f)
                    else: categories["other/"].append(f)

            print(f"Source total files: {len(src_list)}")
            print(f"Target total files: {len(tgt_set)}")
            print(f"\n=== INJECT HONGE ({len(will_inject)}) — jo target me nahi hai ===")
            for cat, files in categories.items():
                print(f"\n  [{cat}] {len(files)} files:")
                for ff in files[:25]:
                    print(f"    + {ff}")
                if len(files)>25:
                    print(f"    ... aur {len(files)-25} files")

            print(f"\n=== SKIP HONGE — EXISTING ({len(will_skip_exist)}) ===")
            for ff in will_skip_exist[:30]:
                print(f"    - {ff}")
            if len(will_skip_exist)>30:
                print(f"    ... aur {len(will_skip_exist)-30}")

            if will_skip_filter:
                print(f"\n=== SKIP — FILTER ({len(will_skip_filter)}) — include me nahi ===")
                for ff in will_skip_filter[:20]:
                    print(f"    x {ff}")

            print(f"\n[+] Summary: INJECT={len(will_inject)}  SKIP_EXIST={len(will_skip_exist)}  SKIP_FILTER={len(will_skip_filter)}")
        except Exception as e:
            print(f"[!] Dry-run failed: {e}")
        sys.exit(0)

    APKMerge(
        source=a.source,
        target=a.target,
        out=a.out,
        workdir=a.workdir,
        skip_existing=not a.no_skip,
        includes=includes,
        raw_fallback=a.raw,
        manifest_mode=a.manifest_mode
    ).execute()
