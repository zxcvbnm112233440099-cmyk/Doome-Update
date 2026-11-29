# ดูเมะอัพล่าสุด — DooMe Update

Flask anime/video website starter with public pages and admin CRUD.

## Run locally
1. Install Python 3.10+
2. `python -m venv .venv`
3. Activate the environment
4. `pip install -r requirements.txt`
5. Set environment variables before running:
   - `ADMIN_USERNAME` (default: admin)
   - `ADMIN_PASSWORD` (must be changed from default)
   - `SECRET_KEY` (set a long random secret)
6. `python app.py`

Open `http://localhost:5000` and admin login at `/admin/login`.

## Features
- Homepage and search
- Anime detail and episode list
- Video player with previous/next episode
- Admin login, dashboard
- Anime create/edit/delete
- Episode create/edit/delete
- File upload (MP4/WebM/MOV/M4V)
- External video URL (MP4, HLS `.m3u8`, or embed URL)
- Admin password change

## Production notes
- Do not deploy with the default admin password.
- Local `uploads/` is ephemeral on most cloud hosts. Use persistent object storage for videos.
- Use PostgreSQL for a multi-instance deployment and persistent storage.
- External links are validated for http/https but source compatibility and embed permission vary.
- Only upload or embed content you are authorized to use.
- Consider CSRF protection, rate limiting, secure cookie settings, and object storage before production launch.
