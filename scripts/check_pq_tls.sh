#!/usr/bin/env bash
# Check that each live domain negotiates post-quantum hybrid TLS (X25519MLKEM768).
# Needs OpenSSL 3.5+ (Git for Windows ships it). Exit code 1 if any host falls back.
# Usage: bash scripts/check_pq_tls.sh [host ...]
set -u

HOSTS=("$@")
if [ ${#HOSTS[@]} -eq 0 ]; then
  HOSTS=(
    www.sanmitratech.in
    mitrabooks.sanmitratech.in
    www.mitrabooks.sanmitratech.in
    mandirmitra.sanmitratech.in
    gruhamitra.sanmitratech.in
    legalmitra.sanmitratech.in
    sanmitra-unified-next-staging-sg.onrender.com
    mitrabooks-erp.vercel.app
    legalmitra.vercel.app
  )
fi

case "$(openssl version 2>/dev/null)" in
  "OpenSSL 3."[5-9]*|"OpenSSL 4."*) ;;
  *) echo "Need OpenSSL 3.5+ (found: $(openssl version 2>/dev/null))"; exit 2 ;;
esac

fail=0
for h in "${HOSTS[@]}"; do
  out=$(echo | timeout 15 openssl s_client -connect "$h:443" -servername "$h" \
        -groups X25519MLKEM768:X25519 -brief 2>&1)
  grp=$(echo "$out" | sed -n 's/.*Negotiated TLS1.3 group: *//p' | head -1)
  if [ "$grp" = "X25519MLKEM768" ]; then
    printf "PQ   %-48s %s\n" "$h" "$grp"
  else
    printf "OLD  %-48s %s\n" "$h" "${grp:-no TLS 1.3 / connection failed}"
    fail=1
  fi
done
exit $fail
