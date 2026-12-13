#!/usr/bin/env bash
# Tunnel ke zariye public link check karta hai aur GitHub run ke Summary page par link likhta hai.
# Job ko kabhi fail nahi karta (sirf khabar deta hai).
set -u
SUMMARY="${GITHUB_STEP_SUMMARY:-/dev/null}"
END_UTC="${SERVER_END_UTC:-?}"

if [ -z "${TUNNEL_HOSTNAME:-}" ]; then
  {
    echo "## Testmaker server chal raha hai"
    echo "TUNNEL_HOSTNAME secret set nahi, is liye link yahan nahi dikha sakta."
    echo "Link Cloudflare dashboard (Zero Trust > Networks > Tunnels > Public Hostname) mein dekhein."
    echo "Server taqreeban **${END_UTC} UTC** par band ho ga."
  } >> "$SUMMARY"
  echo "TUNNEL_HOSTNAME set nahi, public check chhora"
  exit 0
fi

URL="https://${TUNNEL_HOSTNAME}"
CODE="000"
for _ in $(seq 1 36); do          # 36 x 5s = 3 minute tak
  CODE=$(curl -s -o /dev/null -m 10 -w "%{http_code}" "$URL/login/" || echo "000")
  [ "$CODE" -ge 200 ] 2>/dev/null && [ "$CODE" -lt 400 ] && break
  sleep 5
done

if [ "$CODE" -ge 200 ] 2>/dev/null && [ "$CODE" -lt 400 ]; then
  echo "::notice title=Testmaker server LIVE::${URL}"
  {
    echo "## Testmaker server LIVE"
    echo ""
    echo "**Link:** ${URL}"
    echo ""
    echo "- Login page ka jawab: HTTP ${CODE}"
    echo "- Server taqreeban **${END_UTC} UTC** par khud band ho ga"
    echo "- Teacher APK mein API_BASE: \`${URL}\`"
    echo "- Link badla ho to app mein: login screen par school icon lamba dabayein, link likhein, Test, Save"
    echo "- Database har 20 minute baad backup hota hai"
    case "${ROUNDS:-1}" in ''|*[!0-9]*) R=1 ;; *) R=$ROUNDS ;; esac
    if [ "$R" -gt 1 ]; then
      echo "- Is ke baad **$((R-1)) run aur khud chalenge** (har 5 ghante, beech mein 2-3 minute ka waqfa). Rokne ke liye Actions mein chalta aur queue wala dono run Cancel karein"
    else
      echo "- Yeh aakhri run hai: 5 ghante baad server band ho jaye ga"
    fi
  } >> "$SUMMARY"
  echo "LIVE: $URL (HTTP $CODE)"
else
  case "$CODE" in
    400) HINT="TUNNEL_HOSTNAME secret galat lagta hai (https:// na likhein, sirf test.aapka-domain.com)." ;;
    502|530|1033|000) HINT="Tunnel abhi tak connect nahi hua. Cloudflare mein Public Hostname ki URL localhost:8000 aur type HTTP check karein, aur token usi tunnel ka ho." ;;
    *) HINT="Server log dekhein (job ke aakhri step mein)." ;;
  esac
  echo "::warning title=Testmaker link jawab nahi de raha::${URL} (HTTP ${CODE})"
  {
    echo "## Testmaker server chal para hai, lekin link abhi jawab nahi de raha"
    echo ""
    echo "**Link:** ${URL}  (HTTP ${CODE})"
    echo ""
    echo "${HINT}"
  } >> "$SUMMARY"
  echo "WARNING: $URL jawab nahi de raha (HTTP $CODE). $HINT"
fi
exit 0
