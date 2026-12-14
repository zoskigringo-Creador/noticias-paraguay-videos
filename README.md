# Noticias Paraguay - videos automáticos

Cada día, 3 veces (07:00, 14:00 y 20:00 hora de Paraguay), GitHub Actions:
1. Lee noticias de ABC Color, Última Hora, Telefuturo y La Nación (con cupo de fútbol) y tendencias de Paraguay.
2. Gemini elige las mejores y escribe un guion original de ~55 s por noticia.
3. Voz es-PY (edge-tts), imágenes de stock (Pixabay), subtítulos animados, formato 9:16.
4. Manda cada video + título + descripción + hashtags a tu Telegram para publicarlo.

Secretos necesarios (Settings > Secrets and variables > Actions):
`GEMINI_API_KEY`, `PIXABAY_API_KEY`, `TELEGRAM_BOT_TOKEN` (y opcional `TELEGRAM_CHAT_ID`: si falta, se detecta solo)

Prueba manual: pestaña Actions > "Videos de noticias" > Run workflow.
