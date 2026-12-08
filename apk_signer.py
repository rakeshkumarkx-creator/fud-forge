#!/usr/bin/env python3
# apk_signer.py - Pure Python APK v1 JAR signer using cryptography
# Uses cryptography library (already available) to generate RSA key + self-signed cert + PKCS7 signature
# Makes APK installable

import os, sys, base64, hashlib, time, random, string
import zipfile
from io import BytesIO

try:
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography import x509
    from cryptography.x509.oid import NameOID
    from cryptography.hazmat.primitives.serialization import pkcs7
    from datetime import datetime, timedelta, timezone
except ImportError as e:
    print(f"[!] Missing cryptography: {e}")
    sys.exit(1)

def rnd(n=10):
    return "".join(random.choice(string.ascii_lowercase) for _ in range(n))

def gen_key_cert():
    # Generate RSA 2048
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()

    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "US"),
        x509.NameAttribute(NameOID.STATE_OR_PROVINCE_NAME, rnd(5)),
        x509.NameAttribute(NameOID.LOCALITY_NAME, rnd(6)),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, rnd(6)),
        x509.NameAttribute(NameOID.COMMON_NAME, rnd(10)),
    ])

    cert = x509.CertificateBuilder().subject_name(
        subject
    ).issuer_name(
        issuer
    ).public_key(
        public_key
    ).serial_number(
        x509.random_serial_number()
    ).not_valid_before(
        datetime.now(timezone.utc) - timedelta(days=1)
    ).not_valid_after(
        datetime.now(timezone.utc) + timedelta(days=10000)
    ).add_extension(
        x509.BasicConstraints(ca=False, path_length=None), critical=True,
    ).sign(private_key, hashes.SHA256())

    return private_key, cert

def create_manifest(files): # files = list of (name, data)
    lines = []
    lines.append("Manifest-Version: 1.0")
    lines.append(f"Created-By: FUD-FORGE {rnd(6)}")
    lines.append("")
    for name, data in files:
        if name.startswith("META-INF/"):
            continue
        sha = base64.b64encode(hashlib.sha256(data).digest()).decode()
        lines.append(f"Name: {name}")
        lines.append(f"SHA-256-Digest: {sha}")
        lines.append("")
    # Ensure ends with newline
    content = "\r\n".join(lines) + "\r\n"
    return content.encode()

def create_cert_sf(manifest_data):
    # Parse manifest into sections
    manifest_str = manifest_data.decode(errors="ignore")
    # Split sections
    sections = manifest_str.split("\r\n\r\n")
    # First section is main attributes
    main_section = sections[0] if sections else ""
    
    lines = []
    lines.append("Signature-Version: 1.0")
    lines.append(f"Created-By: FUD-FORGE {rnd(6)}")
    # Digest of whole manifest
    manifest_sha = base64.b64encode(hashlib.sha256(manifest_data).digest()).decode()
    lines.append(f"SHA-256-Digest-Manifest: {manifest_sha}")
    # Digest of main attributes
    main_bytes = (main_section + "\r\n\r\n").encode()
    main_sha = base64.b64encode(hashlib.sha256(main_bytes).digest()).decode()
    lines.append(f"SHA-256-Digest-Manifest-Main-Attributes: {main_sha}")
    lines.append("")

    # For each file section (excluding first)
    for sec in sections[1:]:
        if not sec.strip():
            continue
        # Find Name:
        name = None
        for line in sec.split("\r\n"):
            if line.startswith("Name: "):
                name = line[6:]
                break
        if not name:
            continue
        sec_bytes = (sec + "\r\n\r\n").encode()
        sec_sha = base64.b64encode(hashlib.sha256(sec_bytes).digest()).decode()
        lines.append(f"Name: {name}")
        lines.append(f"SHA-256-Digest: {sec_sha}")
        lines.append("")

    content = "\r\n".join(lines) + "\r\n"
    return content.encode()

def sign_apk(input_apk, output_apk):
    print(f"[*] Signing {input_apk} -> {output_apk}")

    # Read input apk, collect files excluding META-INF signatures
    files_to_sign = [] # list of (name, data)
    other_meta_inf = [] # META-INF files not signature (e.g., services)

    with zipfile.ZipFile(input_apk, 'r') as zin:
        for info in zin.infolist():
            if info.is_dir():
                continue
            name = info.filename
            # Skip old signatures
            if name.startswith("META-INF/"):
                low = name.lower()
                if low.endswith(".mf") or low.endswith(".sf") or low.endswith(".rsa") or low.endswith(".dsa") or low.endswith(".ec"):
                    # Skip old signature
                    print(f"  [-] Removing old signature: {name}")
                    continue
                # Keep other META-INF files (like kotlin, services) for now? Actually keep
                data = zin.read(name)
                other_meta_inf.append((name, data))
                continue
            try:
                data = zin.read(name)
            except Exception as e:
                print(f"  [!] Failed to read {name}: {e} — trying to skip encryption flag")
                # Try to read with workaround: if encrypted, zipfile may fail; try raw
                # For encrypted zip, we cannot read; skip this file? But better to fail
                raise
            files_to_sign.append((name, data))

    # Generate key/cert
    print("[*] Generating RSA 2048 key + self-signed cert...")
    private_key, cert = gen_key_cert()

    # Create MANIFEST.MF
    print(f"[*] Creating MANIFEST.MF for {len(files_to_sign)} files...")
    manifest_data = create_manifest(files_to_sign + other_meta_inf)

    # Create CERT.SF
    print("[*] Creating CERT.SF...")
    cert_sf_data = create_cert_sf(manifest_data)

    # Create CERT.RSA as PKCS7 signed data of CERT.SF
    print("[*] Signing CERT.SF -> CERT.RSA (PKCS7)...")
    
    # PKCS7 signature builder
    builder = pkcs7.PKCS7SignatureBuilder().set_data(cert_sf_data)
    builder = builder.add_signer(cert, private_key, hashes.SHA256())
    options = [pkcs7.PKCS7Options.Binary]
    pkcs7_der = builder.sign(serialization.Encoding.DER, options)

    # Now build output APK
    print(f"[*] Building signed APK: {output_apk}")
    with zipfile.ZipFile(output_apk, 'w', zipfile.ZIP_DEFLATED) as zout:
        # Write original files
        for name, data in files_to_sign:
            zout.writestr(name, data)
        # Write other META-INF files that were not signatures
        for name, data in other_meta_inf:
            zout.writestr(name, data)
        # Write new signatures
        zout.writestr("META-INF/MANIFEST.MF", manifest_data)
        zout.writestr("META-INF/CERT.SF", cert_sf_data)
        zout.writestr("META-INF/CERT.RSA", pkcs7_der)

    print(f"[+] Signed APK ready: {output_apk} ({os.path.getsize(output_apk)/1024/1024:.2f} MB)")
    sha = hashlib.sha256(open(output_apk,"rb").read()).hexdigest()
    print(f"[+] SHA256: {sha}")
    return output_apk

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python3 apk_signer.py input.apk output_signed.apk")
        sys.exit(1)
    sign_apk(sys.argv[1], sys.argv[2])
