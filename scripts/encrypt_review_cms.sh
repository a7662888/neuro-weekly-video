#!/usr/bin/env bash
set -euo pipefail

# Only a public DER certificate is read. Never accept or store a private key.
cert_b64="$1"
draft_dir="$2"
out="$3"
scratch="$(mktemp -d)"
trap 'rm -rf -- "$scratch"' EXIT
base64 --decode -- "$cert_b64" > "$scratch/recipient.der"
openssl x509 -inform DER -in "$scratch/recipient.der" -noout -checkend 0
openssl x509 -inform DER -in "$scratch/recipient.der" -out "$scratch/recipient.pem"
tar -C "$draft_dir" -cf - 03_成片 |
  openssl cms -encrypt -binary -aes-256-cbc -outform DER \
    -out "$scratch/review.tar.p7m" "$scratch/recipient.pem"
mv -- "$scratch/review.tar.p7m" "$out"
