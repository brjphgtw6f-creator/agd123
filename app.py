
import os
import uuid
import sqlite3
import hmac

from flask import (
    Flask, render_template, render_template_string,
    request, redirect, session, send_from_directory, abort
)
from werkzeug.security import (
    generate_password_hash, check_password_hash
)
from werkzeug.utils import secure_filename

from database import connect
import likes

app = Flask(__name__)

app.secret_key = os.environ.get("SECRET_KEY")
ADMIN_PASSWORD = os.environ.get("ADMIN_PASSWORD")

if not app.secret_key:
    raise RuntimeError("SECRET_KEY fehlt!")

UPLOAD_FOLDER = "uploads"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024

ALLOWED = {"png", "jpg", "jpeg", "gif", "webp", "mp4", "webm"}
PROFILE_ALLOWED = {"png", "jpg", "jpeg", "webp"}


def allowed_file(filename, allowed):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in allowed
    )


def admin_required():
    if not session.get("is_admin"):
        abort(403)


def delete_upload_if_unused(db, filename):
    if not filename:
        return

    filename = os.path.basename(filename)

    post_file = db.execute(
        "SELECT id FROM posts WHERE filename = ?",
        (filename,)
    ).fetchone()

    profile_file = db.execute(
        "SELECT id FROM users WHERE profile_picture = ?",
        (filename,)
    ).fetchone()

    if not post_file and not profile_file:
        path = os.path.join(UPLOAD_FOLDER, filename)
        if os.path.isfile(path):
            os.remove(path)


# GEBANNTE BENUTZER AUTOMATISCH ABMELDEN
@app.before_request
def check_banned_user():
    username = session.get("user")

    if not username:
        return

    db = connect()
    try:
        user = db.execute(
            "SELECT is_banned FROM users WHERE username = ?",
            (username,)
        ).fetchone()
    finally:
        db.close()

    if user is None or user["is_banned"]:
        session.pop("user", None)
        if request.endpoint not in ("login", "register"):
            return "Dein Konto ist gesperrt oder existiert nicht mehr.", 403


# STARTSEITE
@app.route("/")
def home():
    db = connect()
    try:
        posts = db.execute("""
            SELECT posts.*,
            (SELECT COUNT(*) FROM likes
             WHERE likes.post_id = posts.id) AS like_count
            FROM posts
            ORDER BY posts.id DESC
        """).fetchall()

        comments = db.execute("""
            SELECT * FROM comments ORDER BY id ASC
        """).fetchall()
    finally:
        db.close()

    return render_template(
        "index.html",
        user=session.get("user"),
        is_admin=bool(session.get("is_admin")),
        posts=posts,
        comments=comments
    )


# ADMIN LOGIN
@app.route("/admin-login", methods=["GET", "POST"])
def admin_login():
    if not ADMIN_PASSWORD:
        return "ADMIN_PASSWORD fehlt in den Render Environment Variables.", 503

    if request.method == "POST":
        password = request.form.get("password", "")

        if hmac.compare_digest(password, ADMIN_PASSWORD):
            session["is_admin"] = True
            return redirect("/admin")

        return "Falsches Admin-Passwort", 401

    return render_template_string("""
    <!DOCTYPE html>
    <html lang="de">
    <head>
        <meta charset="UTF-8">
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>AGD123 Admin Login</title>
        <style>
            * { box-sizing: border-box; }
            body {
                margin: 0;
                background: #09090d;
                color: white;
                font-family: Arial;
                min-height: 100vh;
                display: grid;
                place-items: center;
            }
            form {
                background: #171720;
                border: 1px solid #292936;
                padding: 30px;
                border-radius: 18px;
                width: min(340px, 90%);
            }
            input, button {
                width: 100%;
                padding: 14px;
                margin-top: 14px;
                border: 0;
                border-radius: 9px;
            }
            input {
                background: #252530;
                color: white;
            }
            button {
                background: #963fff;
                color: white;
                cursor: pointer;
                font-weight: bold;
            }
        </style>
    </head>
    <body>
        <form method="POST">
            <h2>AGD123 Admin</h2>
            <p>Admin Passwort eingeben</p>
            <input type="password" name="password"
                   placeholder="Passwort" required>
            <button type="submit">Einloggen</button>
        </form>
    </body>
    </html>
    """)


# ADMIN DASHBOARD
@app.route("/admin")
def admin_dashboard():
    admin_required()

    db = connect()
    try:
        users = db.execute("""
            SELECT id, username, is_banned, is_admin
            FROM users
            ORDER BY id DESC
        """).fetchall()

        posts = db.execute("""
            SELECT id, username, content, created_at
            FROM posts
            ORDER BY id DESC
        """).fetchall()

        user_count = db.execute(
            "SELECT COUNT(*) FROM users"
        ).fetchone()[0]

        banned_count = db.execute(
            "SELECT COUNT(*) FROM users WHERE is_banned = 1"
        ).fetchone()[0]

        post_count = db.execute(
            "SELECT COUNT(*) FROM posts"
        ).fetchone()[0]
    finally:
        db.close()

    return render_template(
        "admin.html",
        users=users,
        posts=posts,
        user_count=user_count,
        banned_count=banned_count,
        post_count=post_count
    )


# BENUTZER BANNEN
@app.route("/admin/ban/<int:user_id>", methods=["POST"])
def ban_user(user_id):
    admin_required()

    db = connect()
    try:
        target = db.execute(
            "SELECT * FROM users WHERE id = ?",
            (user_id,)
        ).fetchone()

        if target is None:
            abort(404)

        if target["is_admin"]:
            return "Admin-Konten können nicht gebannt werden.", 403

        if target["username"] == session.get("user"):
            return "Du kannst dich nicht selbst bannen.", 403

        db.execute(
            "UPDATE users SET is_banned = 1 WHERE id = ?",
            (user_id,)
        )
        db.commit()
    finally:
        db.close()

    return redirect("/admin")


# BENUTZER ENTBANNEN
@app.route("/admin/unban/<int:user_id>", methods=["POST"])
def unban_user(user_id):
    admin_required()

    db = connect()
    try:
        db.execute(
            "UPDATE users SET is_banned = 0 WHERE id = ?",
            (user_id,)
        )
        db.commit()
    finally:
        db.close()

    return redirect("/admin")


# ADMIN LOGOUT
@app.route("/admin-logout")
def admin_logout():
    session.pop("is_admin", None)
    return redirect("/")


# REGISTRIERUNG
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        if len(username) < 3 or len(username) > 30:
            return "Benutzername muss 3 bis 30 Zeichen haben."

        if len(password) < 8:
            return "Passwort muss mindestens 8 Zeichen haben."

        db = connect()
        try:
            db.execute("""
                INSERT INTO users (username, password)
                VALUES (?, ?)
            """, (username, generate_password_hash(password)))
            db.commit()
            session["user"] = username
            return redirect("/")
        except sqlite3.IntegrityError:
            return "Benutzername bereits vergeben."
        finally:
            db.close()

    return render_template("register.html")


# LOGIN
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")

        db = connect()
        try:
            user = db.execute(
                "SELECT * FROM users WHERE username = ?",
                (username,)
            ).fetchone()
        finally:
            db.close()

        if user and check_password_hash(user["password"], password):
            if user["is_banned"]:
                return "Dein Konto wurde gesperrt.", 403

            session["user"] = username
            return redirect("/")

        return "Falscher Benutzername oder Passwort."

    return render_template("login.html")


# BEITRAG ERSTELLEN
@app.route("/post", methods=["POST"])
def create_post():
    if "user" not in session:
        return redirect("/login")

    content = request.form.get("content", "").strip()
    file = request.files.get("file")
    filename = None

    if file and file.filename:
        if not allowed_file(file.filename, ALLOWED):
            return "Dateityp nicht erlaubt."

        ext = secure_filename(file.filename).rsplit(".", 1)[1].lower()
        filename = uuid.uuid4().hex + "." + ext
        file.save(os.path.join(UPLOAD_FOLDER, filename))

    if not content and not filename:
        return redirect("/")

    db = connect()
    try:
        db.execute("""
            INSERT INTO posts (username, content, filename)
            VALUES (?, ?, ?)
        """, (session["user"], content, filename))
        db.commit()
    finally:
        db.close()

    return redirect("/")


# BEITRAG LÖSCHEN
@app.route("/delete-post/<int:post_id>", methods=["POST"])
def delete_post(post_id):
    username = session.get("user")
    admin = bool(session.get("is_admin"))

    if not username and not admin:
        return redirect("/login")

    db = connect()
    try:
        post = db.execute(
            "SELECT * FROM posts WHERE id = ?",
            (post_id,)
        ).fetchone()

        if not post:
            abort(404)

        if not admin and post["username"] != username:
            abort(403)

        db.execute(
            "DELETE FROM comments WHERE post_id = ?",
            (post_id,)
        )
        db.execute(
            "DELETE FROM likes WHERE post_id = ?",
            (post_id,)
        )
        db.execute(
            "DELETE FROM posts WHERE id = ?",
            (post_id,)
        )
        db.commit()

        delete_upload_if_unused(db, post["filename"])
    finally:
        db.close()

    return redirect("/")


# KOMMENTAR ERSTELLEN
@app.route("/comment/<int:post_id>", methods=["POST"])
def add_comment(post_id):
    if "user" not in session:
        return redirect("/login")

    content = request.form.get("content", "").strip()

    if not content or len(content) > 500:
        return redirect("/")

    db = connect()
    try:
        post = db.execute(
            "SELECT id FROM posts WHERE id = ?",
            (post_id,)
        ).fetchone()

        if not post:
            abort(404)

        db.execute("""
            INSERT INTO comments (post_id, username, content)
            VALUES (?, ?, ?)
        """, (post_id, session["user"], content))
        db.commit()
    finally:
        db.close()

    return redirect("/")


# KOMMENTAR LÖSCHEN
@app.route("/delete-comment/<int:comment_id>", methods=["POST"])
def delete_comment(comment_id):
    username = session.get("user")
    admin = bool(session.get("is_admin"))

    if not username and not admin:
        return redirect("/login")

    db = connect()
    try:
        comment = db.execute("""
            SELECT comments.*, posts.username AS post_owner
            FROM comments
            JOIN posts ON posts.id = comments.post_id
            WHERE comments.id = ?
        """, (comment_id,)).fetchone()

        if not comment:
            abort(404)

        allowed = (
            admin
            or comment["username"] == username
            or comment["post_owner"] == username
        )

        if not allowed:
            abort(403)

        db.execute(
            "DELETE FROM comments WHERE id = ?",
            (comment_id,)
        )
        db.commit()
    finally:
        db.close()

    return redirect("/")


# LIKES
@app.route("/like/<int:post_id>", methods=["POST"])
def like(post_id):
    if "user" not in session:
        return redirect("/login")

    db = connect()
    try:
        post = db.execute(
            "SELECT id FROM posts WHERE id = ?",
            (post_id,)
        ).fetchone()

        if not post:
            abort(404)

        existing = db.execute("""
            SELECT id FROM likes
            WHERE post_id = ? AND username = ?
        """, (post_id, session["user"])).fetchone()

        if existing:
            db.execute("""
                DELETE FROM likes
                WHERE post_id = ? AND username = ?
            """, (post_id, session["user"]))
        else:
            db.execute("""
                INSERT INTO likes (post_id, username)
                VALUES (?, ?)
            """, (post_id, session["user"]))

        db.commit()
    finally:
        db.close()

    return redirect("/")


# DATEIEN
@app.route("/uploads/<filename>")
def uploaded_file(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)


# PROFILE
@app.route("/profile/<username>", methods=["GET", "POST"])
def profile(username):
    db = connect()
    try:
        user = db.execute(
            "SELECT * FROM users WHERE username = ?",
            (username,)
        ).fetchone()

        if user is None:
            abort(404)

        if request.method == "POST":
            if session.get("user") != username:
                abort(403)

            file = request.files.get("profile_picture")

            if not file or not file.filename:
                return "Bitte ein Bild auswählen."

            if not allowed_file(file.filename, PROFILE_ALLOWED):
                return "Nur PNG, JPG und WEBP erlaubt."

            ext = secure_filename(file.filename).rsplit(".", 1)[1].lower()
            filename = uuid.uuid4().hex + "." + ext
            file.save(os.path.join(UPLOAD_FOLDER, filename))

            old_picture = user["profile_picture"]

            db.execute("""
                UPDATE users
                SET profile_picture = ?
                WHERE username = ?
            """, (filename, username))
            db.commit()

            delete_upload_if_unused(db, old_picture)
            return redirect(f"/profile/{username}")

        posts = db.execute("""
            SELECT * FROM posts
            WHERE username = ?
            ORDER BY id DESC
        """, (username,)).fetchall()
    finally:
        db.close()

    return render_template(
        "profile.html",
        profile_user=user,
        posts=posts,
        user=session.get("user"),
        is_admin=bool(session.get("is_admin"))
    )


# LOGOUT
@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")


if __name__ == "__main__":
    app.run(debug=False)
