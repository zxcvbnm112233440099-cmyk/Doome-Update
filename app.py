import os, sqlite3, secrets
from pathlib import Path
from functools import wraps
from urllib.parse import urlparse
from flask import Flask, render_template, request, redirect, url_for, session, flash, abort, jsonify
from werkzeug.security import generate_password_hash, check_password_hash
from werkzeug.utils import secure_filename

APP_DIR = Path(__file__).parent
UPLOAD_DIR = APP_DIR / "uploads"
UPLOAD_DIR.mkdir(exist_ok=True)
DB_PATH = os.environ.get("DATABASE_PATH", str(APP_DIR / "anime.db"))
ADMIN_USER = os.environ.get("ADMIN_USERNAME", "admin")
ADMIN_PASS = os.environ.get("ADMIN_PASSWORD", "change-this-password")
SECRET_KEY = os.environ.get("SECRET_KEY") or secrets.token_hex(32)
MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "800"))

app = Flask(__name__)
app.secret_key = SECRET_KEY
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024
app.config["UPLOAD_FOLDER"] = str(UPLOAD_DIR)

ALLOWED_UPLOADS = {"mp4", "webm", "mov", "m4v"}
ALLOWED_IMAGES = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
    "image/gif": "gif",
}

def db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn

def init_db():
    with db() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS admins(
          id INTEGER PRIMARY KEY, username TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS anime(
          id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT NOT NULL, alt_title TEXT DEFAULT '',
          cover TEXT DEFAULT '', banner TEXT DEFAULT '', description TEXT DEFAULT '',
          category TEXT DEFAULT '', status TEXT DEFAULT 'published',
          created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        CREATE TABLE IF NOT EXISTS episodes(
          id INTEGER PRIMARY KEY AUTOINCREMENT, anime_id INTEGER NOT NULL,
          number INTEGER NOT NULL, title TEXT DEFAULT '', source_type TEXT NOT NULL,
          source TEXT NOT NULL, status TEXT DEFAULT 'published',
          created_at TEXT DEFAULT CURRENT_TIMESTAMP,
          FOREIGN KEY(anime_id) REFERENCES anime(id) ON DELETE CASCADE
        );
        CREATE TABLE IF NOT EXISTS logs(
          id INTEGER PRIMARY KEY AUTOINCREMENT, admin TEXT, action TEXT,
          created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """)
        existing = c.execute("SELECT id FROM admins WHERE username=?", (ADMIN_USER,)).fetchone()
        if not existing:
            c.execute("INSERT INTO admins(username,password_hash) VALUES (?,?)",
                      (ADMIN_USER, generate_password_hash(ADMIN_PASS)))
        c.commit()

def log(action):
    with db() as c:
        c.execute("INSERT INTO logs(admin,action) VALUES (?,?)",
                  (session.get("admin"), action))

def admin_required(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        if not session.get("admin"):
            return redirect(url_for("admin_login", next=request.path))
        return fn(*args, **kwargs)
    return wrapped

def get_anime(aid, admin=False):
    with db() as c:
        a = c.execute("SELECT * FROM anime WHERE id=?", (aid,)).fetchone()
        if not a: return None
        condition = "" if admin else " AND status='published'"
        eps = c.execute(f"SELECT * FROM episodes WHERE anime_id=?{condition} ORDER BY number",
                        (aid,)).fetchall()
        return a, eps

def valid_video_url(value):
    parsed = urlparse(value.strip())
    return parsed.scheme in ("http", "https") and bool(parsed.netloc)

@app.route("/")
def home():
    q = request.args.get("q","").strip()
    with db() as c:
        if q:
            items = c.execute("""SELECT * FROM anime WHERE status='published'
                AND (title LIKE ? OR alt_title LIKE ?) ORDER BY created_at DESC""",
                (f"%{q}%", f"%{q}%")).fetchall()
        else:
            items = c.execute("SELECT * FROM anime WHERE status='published' ORDER BY created_at DESC").fetchall()
        latest = c.execute("""SELECT episodes.*, anime.title anime_title, anime.cover
            FROM episodes JOIN anime ON anime.id=episodes.anime_id
            WHERE anime.status='published' AND episodes.status='published'
            ORDER BY episodes.created_at DESC LIMIT 12""").fetchall()
    return render_template("home.html", anime=items, latest=latest, query=q)

@app.route("/anime/<int:aid>")
def anime_detail(aid):
    result = get_anime(aid)
    if not result: abort(404)
    a, eps = result
    return render_template("anime.html", anime=a, episodes=eps)

@app.route("/watch/<int:episode_id>")
def watch(episode_id):
    with db() as c:
        ep = c.execute("""SELECT episodes.*, anime.title anime_title, anime.cover
            FROM episodes JOIN anime ON anime.id=episodes.anime_id
            WHERE episodes.id=? AND episodes.status='published' AND anime.status='published'""",
            (episode_id,)).fetchone()
        if not ep: abort(404)
        eps = c.execute("SELECT * FROM episodes WHERE anime_id=? AND status='published' ORDER BY number",
                        (ep["anime_id"],)).fetchall()
    prev_ep = next((x for i,x in enumerate(eps) if x["id"]==episode_id and i>0), None)
    next_ep = next((eps[i+1] for i,x in enumerate(eps) if x["id"]==episode_id and i<len(eps)-1), None)
    return render_template("watch.html", episode=ep, episodes=eps, prev_ep=prev_ep, next_ep=next_ep)

@app.route("/admin/login", methods=["GET","POST"])
def admin_login():
    if session.get("admin"): return redirect(url_for("dashboard"))
    if request.method == "POST":
        username=request.form.get("username","").strip()
        password=request.form.get("password","")
        with db() as c:
            row=c.execute("SELECT * FROM admins WHERE username=?", (username,)).fetchone()
        if row and check_password_hash(row["password_hash"], password):
            session.clear()
            session["admin"]=username
            flash("เข้าสู่ระบบสำเร็จ","success")
            return redirect(request.args.get("next") or url_for("dashboard"))
        flash("ชื่อผู้ใช้หรือรหัสผ่านไม่ถูกต้อง","error")
    return render_template("admin/login.html")

@app.route("/admin/logout")
def admin_logout():
    session.clear()
    flash("ออกจากระบบแล้ว","success")
    return redirect(url_for("home"))

@app.route("/admin")
@admin_required
def dashboard():
    with db() as c:
        anime_count=c.execute("SELECT COUNT(*) FROM anime").fetchone()[0]
        ep_count=c.execute("SELECT COUNT(*) FROM episodes").fetchone()[0]
        recent=c.execute("SELECT * FROM anime ORDER BY created_at DESC LIMIT 8").fetchall()
    return render_template("admin/dashboard.html", anime_count=anime_count, ep_count=ep_count, recent=recent)

@app.route("/admin/anime")
@admin_required
def admin_anime():
    with db() as c:
        rows=c.execute("SELECT * FROM anime ORDER BY created_at DESC").fetchall()
    return render_template("admin/anime_list.html", anime=rows)

@app.route("/admin/anime/add", methods=["GET","POST"])
@admin_required
def anime_add():
    if request.method=="POST":
        title=request.form.get("title","").strip()
        if not title:
            flash("กรุณากรอกชื่ออนิเมะ","error")
            return render_template("admin/anime_form.html", anime=None)
        with db() as c:
            cur=c.execute("""INSERT INTO anime(title,alt_title,cover,banner,description,category,status)
                VALUES(?,?,?,?,?,?,?)""", (title,request.form.get("alt_title",""),request.form.get("cover",""),
                request.form.get("banner",""),request.form.get("description",""),request.form.get("category",""),
                request.form.get("status","published")))
            aid=cur.lastrowid
        log(f"เพิ่มอนิเมะ: {title}")
        flash("เพิ่มอนิเมะเรียบร้อย","success")
        return redirect(url_for("episode_list", aid=aid))
    return render_template("admin/anime_form.html", anime=None)

@app.route("/admin/anime/<int:aid>/edit", methods=["GET","POST"])
@admin_required
def anime_edit(aid):
    with db() as c: a=c.execute("SELECT * FROM anime WHERE id=?", (aid,)).fetchone()
    if not a: abort(404)
    if request.method=="POST":
        with db() as c:
            c.execute("""UPDATE anime SET title=?,alt_title=?,cover=?,banner=?,description=?,category=?,status=?
                WHERE id=?""", (request.form.get("title","").strip(),request.form.get("alt_title",""),
                request.form.get("cover",""),request.form.get("banner",""),request.form.get("description",""),
                request.form.get("category",""),request.form.get("status","published"),aid))
        log(f"แก้ไขอนิเมะ ID {aid}")
        flash("บันทึกการแก้ไขแล้ว","success")
        return redirect(url_for("admin_anime"))
    return render_template("admin/anime_form.html", anime=a)

@app.route("/admin/anime/<int:aid>/delete", methods=["POST"])
@admin_required
def anime_delete(aid):
    with db() as c:
        a=c.execute("SELECT title FROM anime WHERE id=?", (aid,)).fetchone()
        if not a: abort(404)
        c.execute("DELETE FROM anime WHERE id=?", (aid,))
    log(f"ลบอนิเมะ: {a['title']}")
    flash("ลบอนิเมะและตอนที่เกี่ยวข้องแล้ว","success")
    return redirect(url_for("admin_anime"))

@app.route("/admin/anime/<int:aid>/episodes")
@admin_required
def episode_list(aid):
    result=get_anime(aid, admin=True)
    if not result: abort(404)
    a, eps=result
    return render_template("admin/episode_list.html", anime=a, episodes=eps)

@app.route("/admin/anime/<int:aid>/episodes/add", methods=["GET","POST"])
@admin_required
def episode_add(aid):
    with db() as c: a=c.execute("SELECT * FROM anime WHERE id=?", (aid,)).fetchone()
    if not a: abort(404)
    if request.method=="POST":
        number=request.form.get("number","").strip()
        title=request.form.get("title","").strip()
        source_type=request.form.get("source_type","url")
        source=""
        if source_type=="upload":
            f=request.files.get("video_file")
            if not f or not f.filename:
                flash("เลือกไฟล์วิดีโอก่อน","error")
                return render_template("admin/episode_form.html", anime=a, episode=None)
            ext=f.filename.rsplit(".",1)[-1].lower() if "." in f.filename else ""
            if ext not in ALLOWED_UPLOADS:
                flash("ไฟล์ไม่รองรับ ใช้ MP4, WebM, MOV หรือ M4V","error")
                return render_template("admin/episode_form.html", anime=a, episode=None)
            filename=secure_filename(f.filename)
            filename=f"{secrets.token_hex(8)}_{filename}"
            f.save(UPLOAD_DIR/filename)
            source=url_for("uploaded_video", filename=filename)
            source_type="upload"
        else:
            source=request.form.get("source","").strip()
            if not valid_video_url(source):
                flash("URL ไม่ถูกต้อง ต้องเป็นลิงก์ http หรือ https","error")
                return render_template("admin/episode_form.html", anime=a, episode=None)
        try: number=int(number)
        except: number=0
        if number<1:
            flash("เลขตอนต้องเป็นเลขตั้งแต่ 1 ขึ้นไป","error")
            return render_template("admin/episode_form.html", anime=a, episode=None)
        with db() as c:
            c.execute("""INSERT INTO episodes(anime_id,number,title,source_type,source,status)
                VALUES(?,?,?,?,?,?)""", (aid,number,title,source_type,source,request.form.get("status","published")))
        log(f"เพิ่มตอน {number} ของอนิเมะ ID {aid}")
        flash("เพิ่มตอนแล้ว","success")
        return redirect(url_for("episode_list", aid=aid))
    return render_template("admin/episode_form.html", anime=a, episode=None)

@app.route("/admin/episodes/<int:eid>/edit", methods=["GET","POST"])
@admin_required
def episode_edit(eid):
    with db() as c:
        ep=c.execute("SELECT * FROM episodes WHERE id=?", (eid,)).fetchone()
        a=c.execute("SELECT * FROM anime WHERE id=?", (ep["anime_id"],)).fetchone() if ep else None
    if not ep: abort(404)
    if request.method=="POST":
        source_type=request.form.get("source_type","url")
        source=request.form.get("source","").strip()
        new_file=request.files.get("video_file")
        if source_type=="upload":
            if new_file and new_file.filename:
                ext=new_file.filename.rsplit(".",1)[-1].lower() if "." in new_file.filename else ""
                if ext not in ALLOWED_UPLOADS:
                    flash("ไฟล์ไม่รองรับ","error")
                    return render_template("admin/episode_form.html", anime=a, episode=ep)
                name=f"{secrets.token_hex(8)}_{secure_filename(new_file.filename)}"
                new_file.save(UPLOAD_DIR/name)
                source=url_for("uploaded_video", filename=name)
            else:
                # ไม่ได้เลือกไฟล์ใหม่: ใช้วิดีโออัปโหลดเดิมต่อ
                if ep["source_type"]=="upload" and ep["source"]:
                    source=ep["source"]
                else:
                    flash("เลือกไฟล์วิดีโอก่อน","error")
                    return render_template("admin/episode_form.html", anime=a, episode=ep)
        elif not valid_video_url(source):
            flash("URL ไม่ถูกต้อง","error")
            return render_template("admin/episode_form.html", anime=a, episode=ep)
        with db() as c:
            c.execute("""UPDATE episodes SET number=?,title=?,source_type=?,source=?,status=? WHERE id=?""",
                (request.form.get("number",ep["number"]),request.form.get("title",""),source_type,source,
                 request.form.get("status","published"),eid))
        log(f"แก้ไขตอน ID {eid}")
        flash("แก้ไขตอนแล้ว","success")
        return redirect(url_for("episode_list", aid=a["id"]))
    return render_template("admin/episode_form.html", anime=a, episode=ep)

@app.route("/admin/episodes/<int:eid>/delete", methods=["POST"])
@admin_required
def episode_delete(eid):
    with db() as c:
        ep=c.execute("SELECT * FROM episodes WHERE id=?", (eid,)).fetchone()
        if not ep: abort(404)
        aid=ep["anime_id"]
        c.execute("DELETE FROM episodes WHERE id=?", (eid,))
    log(f"ลบตอน ID {eid}")
    flash("ลบตอนแล้ว","success")
    return redirect(url_for("episode_list", aid=aid))

@app.route("/uploads/<path:filename>")
def uploaded_video(filename):
    # Local uploads are for development/small deployments. Use persistent object storage in production.
    from flask import send_from_directory
    return send_from_directory(UPLOAD_DIR, filename)

@app.route("/admin/upload-image", methods=["POST"])
@admin_required
def upload_image():
    f = request.files.get("image")
    if not f or not f.filename:
        return jsonify(error="ไม่พบไฟล์รูปภาพ"), 400
    ext = ALLOWED_IMAGES.get((f.mimetype or "").lower())
    if not ext:
        return jsonify(error="รองรับเฉพาะ JPG, PNG, WebP และ GIF"), 400
    name = f"img_{secrets.token_hex(8)}.{ext}"
    f.save(UPLOAD_DIR / name)
    log(f"อัปโหลดรูป {name}")
    return jsonify(url=url_for("uploaded_video", filename=name))

@app.route("/admin/settings", methods=["GET","POST"])
@admin_required
def admin_settings():
    if request.method=="POST":
        old=request.form.get("old_password","")
        new=request.form.get("new_password","")
        with db() as c:
            row=c.execute("SELECT * FROM admins WHERE username=?", (session["admin"],)).fetchone()
            if not row or not check_password_hash(row["password_hash"],old):
                flash("รหัสผ่านเดิมไม่ถูกต้อง","error")
            elif len(new)<10:
                flash("รหัสผ่านใหม่ต้องยาวอย่างน้อย 10 ตัวอักษร","error")
            else:
                c.execute("UPDATE admins SET password_hash=? WHERE username=?",
                          (generate_password_hash(new),session["admin"]))
                flash("เปลี่ยนรหัสผ่านแล้ว","success")
    return render_template("admin/settings.html")

@app.errorhandler(413)
def too_large(e):
    flash(f"ไฟล์ใหญ่เกินขนาดที่กำหนด ({MAX_UPLOAD_MB} MB)","error")
    return redirect(request.referrer or url_for("home"))

@app.context_processor
def inject_common():
    return {"site_name":"ดูเมะอัพล่าสุด", "admin_name":session.get("admin")}

init_db()
if __name__=="__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT",5000)), debug=True)
