#!/usr/bin/env bash
# Run ke aakhir mein server.log aur cloudflared.log mein aam masle dhoondta hai aur
# GitHub run ke Summary page par "Masle aur hal" likhta hai.
# Log ki lines kabhi nahi chhapta (kahin kuch private na ho), sirf pehchan aur hal likhta hai.
# Job ko kabhi fail nahi karta.
set -u
SUMMARY="${GITHUB_STEP_SUMMARY:-/dev/stdout}"
SLOG="${SERVER_LOG:-server.log}"
CLOG="${TUNNEL_LOG:-cloudflared.log}"
FOUND=0
OUT=$(mktemp)

hit() {  # hit <file> <regex> <title> <hal>
  [ -f "$1" ] || return 0
  local n
  n=$(grep -ciE "$2" "$1" 2>/dev/null || true)
  if [ "${n:-0}" -gt 0 ]; then
    FOUND=$((FOUND + 1))
    {
      echo "### $3"
      echo "$4"
      echo
    } >> "$OUT"
  fi
}

# ---- Django server ----
hit "$SLOG" 'DisallowedHost|Invalid HTTP_HOST header' \
  "Host qabool nahi (DisallowedHost)" \
  "**Hal:** \`TUNNEL_HOSTNAME\` secret galat ya khali hai. Sirf \`test.aapka-domain.com\` likhein, \`https://\` ke baghair. Secret theek kar ke workflow dobara chalayen."
hit "$SLOG" 'CSRF (verification|token)|CSRF cookie' \
  "Login/form par CSRF error" \
  "**Hal:** Wohi \`TUNNEL_HOSTNAME\` wala masla. Secret sahi karein aur workflow dobara chalayen."
hit "$SLOG" "ModuleNotFoundError|No module named|ImportError" \
  "Python package nahi mila" \
  "**Hal:** \`requirements.txt\` mein wo package likhein aur dobara push karein. Check workflow ka \"Python files compile\" step bhi dekhein."
hit "$SLOG" "Table '.*' doesn't exist|Unknown column|OperationalError|Access denied for user|Can't connect to MySQL|django.db.utils" \
  "Database ka masla" \
  "**Hal:** Agar \"Access denied\" ya \"Can't connect\" hai to \`DB_PASSWORD\` / \`DB_HOST\` secrets check karein. Warna aksar purani backup mein naya model nahi hota: naye model ki migration push karein. Phir bhi masla ho to Releases mein \`db-backup\` release ka purana backup hata dein (naya khali database banega)."
hit "$SLOG" 'API_KEY_INVALID|API key not valid|PERMISSION_DENIED|UNAUTHENTICATED|invalid api key' \
  "Gemini key ghalat" \
  "**Hal:** \`GEMINI_API_KEY\` secret check karein. aistudio.google.com/apikey mein key active ho aur poori copy hui ho."
hit "$SLOG" 'RESOURCE_EXHAUSTED|exceeded your current quota|quota exceeded|Too Many Requests|rate limit' \
  "Gemini ki had (quota) poori" \
  "**Hal:** Free key ki rozana ya fi-minute had poori ho gayi. Thori der baad koshish karein ya \`AI_CALL_DELAY\` barhayein ya doosri key lagayein."
hit "$SLOG" 'Address already in use|Error: That port is already in use' \
  "Port 8000 masroof" \
  "**Hal:** Ek hi waqt mein do run na chalayen. Pehla run Cancel karein."
hit "$SLOG" 'Traceback \(most recent call last\)' \
  "Server mein Python error (Traceback)" \
  "**Hal:** Job ke \"Server log (end par)\" step mein neeche tak dekhein, aakhri line galti batati hai."

# ---- Cloudflare tunnel ----
hit "$CLOG" 'Unauthorized|failed to authenticate|Invalid tunnel secret|token is not valid|error parsing tunnel|Provided Tunnel token' \
  "Tunnel token ghalat" \
  "**Hal:** \`TUNNEL_TOKEN\` secret mein sirf \`eyJ...\` wala lamba token ho (\"cloudflared service install\" ke alfaaz nahi). Dobara copy kar ke secret badlein."
hit "$CLOG" 'Unable to reach the origin service|connection refused|dial tcp 127.0.0.1:8000' \
  "Tunnel server tak nahi pahunch raha" \
  "**Hal:** Cloudflare mein Public Hostname ki service HTTP aur URL \`localhost:8000\` ho. Server ka step pehle chalna chahiye."
hit "$CLOG" 'no such host|lookup .* on |i/o timeout|network is unreachable' \
  "Tunnel ke network ka masla" \
  "**Hal:** Aksar waqti hota hai. Workflow dobara chalayen."
hit "$CLOG" 'already registered|duplicate' \
  "Do runner ek hi tunnel par" \
  "**Hal:** Ek waqt mein ek hi run chalayen. Purana run Cancel karein."

# ---- Secrets ki sthiti (sirf naam, qeemat kabhi nahi) ----
SEC=""
for name in TUNNEL_TOKEN GEMINI_API_KEY TUNNEL_HOSTNAME ADMIN_USERNAME ADMIN_PASSWORD; do
  if [ -z "${!name:-}" ]; then SEC="$SEC- \`$name\`: **set nahi**"$'\n'; fi
done

{
  echo "## Masle aur hal"
  echo
  if [ "$FOUND" -eq 0 ]; then
    if [ "${JOB_STATUS:-success}" = "failure" ]; then
      echo "Koi jana-pehchana masla log mein nahi mila, lekin run fail hua. Fail hone wala step kholein aur uski aakhri lines padhein."
    else
      echo "Koi jana-pehchana masla nahi mila."
    fi
    echo
  else
    cat "$OUT"
  fi
  if [ -n "$SEC" ]; then
    echo "### Ye secrets set nahi hain"
    printf '%s' "$SEC"
    echo
    echo "TUNNEL_TOKEN aur GEMINI_API_KEY ke baghair server chalta hi nahi. TUNNEL_HOSTNAME ke baghair link Summary mein nahi dikhta. ADMIN_* ke baghair admin khud nahi banta."
  fi
} >> "$SUMMARY"
rm -f "$OUT"
exit 0
