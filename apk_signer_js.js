#!/usr/bin/env node
// apk_signer_js.js - Pure JS APK v1 signer using node-forge + jszip
// Makes APK installable after raw merge/harden

const fs = require('fs');
const path = require('path');
const JSZip = require('jszip');
const forge = require('node-forge');
const crypto = require('crypto');

function rnd(n=10) {
  const chars = 'abcdefghijklmnopqrstuvwxyz';
  let s='';
  for(let i=0;i<n;i++) s+= chars[Math.floor(Math.random()*chars.length)];
  return s;
}

function b64(bufferOrString) {
  if (Buffer.isBuffer(bufferOrString)) return bufferOrString.toString('base64');
  return Buffer.from(bufferOrString).toString('base64');
}

async function signApk(inputPath, outputPath) {
  console.log(`[*] Signing (JS) ${inputPath} -> ${outputPath}`);

  const data = fs.readFileSync(inputPath);
  const zip = await JSZip.loadAsync(data);

  const filesToSign = []; // {name, data: Buffer}
  const otherMetaInf = [];

  for (const name of Object.keys(zip.files)) {
    const entry = zip.files[name];
    if (entry.dir) continue;
    if (name.startsWith('META-INF/')) {
      const low = name.toLowerCase();
      if (low.endsWith('.mf') || low.endsWith('.sf') || low.endsWith('.rsa') || low.endsWith('.dsa') || low.endsWith('.ec')) {
        console.log(`  [-] Removing old sig: ${name}`);
        continue;
      }
      const buf = await entry.async('nodebuffer');
      otherMetaInf.push({name, data: buf});
      continue;
    }
    try {
      const buf = await entry.async('nodebuffer');
      filesToSign.push({name, data: buf});
    } catch (e) {
      console.log(`  [!] Failed read ${name}: ${e.message} — skipping`);
      // encrypted zip entry — try to skip or fail gracefully
      // For encrypted zip error, we cannot read; we will try to keep original zip data as is? But JSZip already failed to decode data.
      // Instead, we will try to read raw via uncompressed? For now skip
      continue;
    }
  }

  console.log(`[*] Generating RSA 2048 keypair via node-forge...`);
  const keys = forge.pki.rsa.generateKeyPair(2048);
  const cert = forge.pki.createCertificate();
  cert.publicKey = keys.publicKey;
  cert.serialNumber = (Math.floor(Math.random()*1e16)).toString(16);
  cert.validity.notBefore = new Date(Date.now() - 24*3600*1000);
  cert.validity.notAfter = new Date(Date.now() + 10000*24*3600*1000);

  const attrs = [
    {name:'countryName', value:'US'},
    {name:'stateOrProvinceName', value: rnd(5)},
    {name:'localityName', value: rnd(6)},
    {name:'organizationName', value: rnd(6)},
    {name:'commonName', value: rnd(10)},
  ];
  cert.setSubject(attrs);
  cert.setIssuer(attrs);
  cert.setExtensions([{name:'basicConstraints', cA:false}]);
  cert.sign(keys.privateKey, forge.md.sha256.create());

  // Create MANIFEST.MF
  console.log(`[*] Creating MANIFEST.MF for ${filesToSign.length + otherMetaInf.length} files...`);
  let mfLines = [];
  mfLines.push('Manifest-Version: 1.0');
  mfLines.push(`Created-By: FUD-FORGE ${rnd(6)}`);
  mfLines.push('');
  const allFilesForManifest = [...filesToSign, ...otherMetaInf];
  for (const {name, data} of allFilesForManifest) {
    const sha = crypto.createHash('sha256').update(data).digest('base64');
    mfLines.push(`Name: ${name}`);
    mfLines.push(`SHA-256-Digest: ${sha}`);
    mfLines.push('');
  }
  const manifestStr = mfLines.join('\r\n') + '\r\n';
  const manifestBuf = Buffer.from(manifestStr, 'utf8');

  // Create CERT.SF
  console.log(`[*] Creating CERT.SF...`);
  const manifestSections = manifestStr.split('\r\n\r\n');
  const mainSection = manifestSections[0] || '';
  let sfLines = [];
  sfLines.push('Signature-Version: 1.0');
  sfLines.push(`Created-By: FUD-FORGE ${rnd(6)}`);
  const manifestSha = crypto.createHash('sha256').update(manifestBuf).digest('base64');
  sfLines.push(`SHA-256-Digest-Manifest: ${manifestSha}`);
  const mainBytes = Buffer.from(mainSection + '\r\n\r\n', 'utf8');
  const mainSha = crypto.createHash('sha256').update(mainBytes).digest('base64');
  sfLines.push(`SHA-256-Digest-Manifest-Main-Attributes: ${mainSha}`);
  sfLines.push('');

  for (let i=1;i<manifestSections.length;i++) {
    const sec = manifestSections[i];
    if (!sec.trim()) continue;
    let fileName = null;
    for (const line of sec.split('\r\n')) {
      if (line.startsWith('Name: ')) { fileName = line.slice(6); break; }
    }
    if (!fileName) continue;
    const secBytes = Buffer.from(sec + '\r\n\r\n', 'utf8');
    const secSha = crypto.createHash('sha256').update(secBytes).digest('base64');
    sfLines.push(`Name: ${fileName}`);
    sfLines.push(`SHA-256-Digest: ${secSha}`);
    sfLines.push('');
  }
  const certSfStr = sfLines.join('\r\n') + '\r\n';
  const certSfBuf = Buffer.from(certSfStr, 'utf8');

  // Create CERT.RSA as PKCS7 signed data of CERT.SF
  console.log(`[*] Creating CERT.RSA (PKCS7 signed CERT.SF)...`);
  const p7 = forge.pkcs7.createSignedData();
  p7.content = forge.util.createBuffer(certSfBuf.toString('binary'), 'binary');
  p7.addCertificate(cert);
  p7.addSigner({
    key: keys.privateKey,
    certificate: cert,
    digestAlgorithm: forge.pki.oids.sha256,
    authenticatedAttributes: [
      {type: forge.pki.oids.contentType, value: forge.pki.oids.data},
      {type: forge.pki.oids.messageDigest, value: forge.md.sha256.create().update(forge.util.createBuffer(certSfBuf.toString('binary'),'binary')).digest().bytes()},
      {type: forge.pki.oids.signingTime, value: new Date()}
    ]
  });
  p7.sign();
  const p7Der = forge.asn1.toDer(p7.toAsn1()).getBytes();
  const certRsaBuf = Buffer.from(p7Der, 'binary');

  // Build output APK
  console.log(`[*] Building signed APK...`);
  const outZip = new JSZip();
  for (const {name, data} of filesToSign) {
    outZip.file(name, data);
  }
  for (const {name, data} of otherMetaInf) {
    outZip.file(name, data);
  }
  outZip.file('META-INF/MANIFEST.MF', manifestBuf);
  outZip.file('META-INF/CERT.SF', certSfBuf);
  outZip.file('META-INF/CERT.RSA', certRsaBuf);

  const outBuffer = await outZip.generateAsync({type:'nodebuffer', compression:'DEFLATE', compressionOptions:{level:6}});
  fs.writeFileSync(outputPath, outBuffer);

  const sha256 = crypto.createHash('sha256').update(outBuffer).digest('hex');
  console.log(`[+] Signed APK ready: ${outputPath} (${(outBuffer.length/1024/1024).toFixed(2)} MB) SHA256=${sha256.slice(0,16)}...`);
  return outputPath;
}

if (require.main === module) {
  const inPath = process.argv[2];
  const outPath = process.argv[3];
  if (!inPath || !outPath) {
    console.log('Usage: node apk_signer_js.js input.apk output_signed.apk');
    process.exit(1);
  }
  signApk(inPath, outPath).catch(e=>{ console.error(e); process.exit(1); });
}

module.exports = { signApk };
