
import os
import uuid
import sqlite3

from flask import (
    Flask, render_template, request,
    redirect, session, send_from_directory,
    abort
)
from werkzeug.security import (
    generate_password_hash,
    check_password_hash
)
from werkzeug.utils import secure_filename

from database import connect
import likes

app = Flask(__name__)

# Einstellungen
app.secret_key = os.environ.get(
    "SECRET_KEY",
    "agd123-local-secret"
)

UPLOAD_FOLDER = "uploads"
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

app.config["UPLOAD_FOLDER"] = UPLOAD_FOLDER
app.config["MAX_CONTENT_LENGTH"] = 50 * 1024 * 1024

ALLOWED = {
    "png", "jpg", "jpeg", "gif",
    "webp", "mp4", "webm"
}

PROFILE_ALLOWED = {
    "png", "jpg", "jpeg", "webp"
}


def allowed_file(filename, allowed):
    return (
        "." in filename
        and filename.rsplit(".", 1)[1].lower() in allowed
    )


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
            SELECT * FROM comments
            ORDER BY id ASC
        """).fetchall()

    finally:
        db.close()

    return render_template(
        "index.html",
        user=session.get("user"),
        posts=posts,
        comments=comments
    )


# REGISTRIERUNG
@app.route("/register", methods=["GET", "POST"])
def register():
    if request.method == "POST":
        username = request.form.get(
            "username", ""
        ).strip()

        password = request.form.get(
            "password", ""
        )

        if len(username) < 3 or len(username) > 30:
            return "Benutzername muss 3 bis 30 Zeichen haben"

        if len(password) < 8:
            return "Passwort muss mindestens 8 Zeichen haben"

        db = connect()

        try:
            db.execute(
                """
                INSERT INTO users (username, password)
                VALUES (?, ?)
                """,
                (
                    username,
                    generate_password_hash(password)
                )
            )

            db.commit()
            session["user"] = username

            return redirect("/")

        except sqlite3.IntegrityError:
            return "Benutzername bereits vergeben"

        finally:
            db.close()

    return render_template("register.html")


# LOGIN
@app.route("/login", methods=["GET", "POST"])
def login():
    if request.method == "POST":
        username = request.form.get(
            "username", ""
        ).strip()

        password = request.form.get(
            "password", ""
        )

        db = connect()

        try:
            user = db.execute(
                """
                SELECT * FROM users
                WHERE username = ?
                """,
                (username,)
            ).fetchone()

        finally:
            db.close()

        if user and check_password_hash(
            user["password"], password
        ):
            session["user"] = username
            return redirect("/")

        return "Falscher Benutzername oder Passwort"

    return render_template("login.html")


# BEITRAG ERSTELLEN
@app.route("/post", methods=["POST"])
def create_post():
    if "user" not in session:
        return redirect("/login")

    content = request.form.get(
        "content", ""
    ).strip()

    file = request.files.get("file")
    filename = None

    if file and file.filename:
        if not allowed_file(file.filename, ALLOWED):
            return "Dateityp nicht erlaubt"

        ext = secure_filename(
            file.filename
        ).rsplit(".", 1)[1].lower()

        filename = uuid.uuid4().hex + "." + ext

        file.save(
            os.path.join(UPLOAD_FOLDER, filename)
        )

    if not content and not filename:
        return redirect("/")

    db = connect()

    try:
        db.execute(
            """
            INSERT INTO posts
            (username, content, filename)
            VALUES (?, ?, ?)
            """,
            (session["user"], content, filename)
        )

        db.commit()

    finally:
        db.close()

    return redirect("/")


# KOMMENTARE
@app.route("/comment/<int:post_id>", methods=["POST"])
def add_comment(post_id):
    if "user" not in session:
        return redirect("/login")

    content = request.form.get(
        "content", ""
    ).strip()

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

        db.execute(
            """
            INSERT INTO comments
            (post_id, username, content)
            VALUES (?, ?, ?)
            """,
            (post_id, session["user"], content)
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

        existing = db.execute(
            """
            SELECT id FROM likes
            WHERE post_id = ? AND username = ?
            """,
            (post_id, session["user"])
        ).fetchone()

        if existing:
            db.execute(
                """
                DELETE FROM likes
                WHERE post_id = ? AND username = ?
                """,
                (post_id, session["user"])
            )
        else:
            db.execute(
                """
                INSERT INTO likes (post_id, username)
                VALUES (?, ?)
                """,
                (post_id, session["user"])
            )

        db.commit()

    finally:
        db.close()

    return redirect("/")


# DATEIEN ANZEIGEN
@app.route("/uploads/<filename>")
def uploaded_file(filename):
    return send_from_directory(
        UPLOAD_FOLDER,
        filename
    )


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

            file = request.files.get(
                "profile_picture"
            )

            if not file or not file.filename:
                return "Bitte ein Bild auswählen"

            if not allowed_file(
                file.filename,
                PROFILE_ALLOWED
            ):
                return "Nur PNG, JPG und WEBP erlaubt"

            ext = secure_filename(
                file.filename
            ).rsplit(".", 1)[1].lower()

            filename = uuid.uuid4().hex + "." + ext

            file.save(
                os.path.join(UPLOAD_FOLDER, filename)
            )

            db.execute(
                """
                UPDATE users
                SET profile_picture = ?
                WHERE username = ?
                """,
                (filename, username)
            )

            db.commit()

            return redirect(
                f"/profile/{username}"
            )

        posts = db.execute(
            """
            SELECT * FROM posts
            WHERE username = ?
            ORDER BY id DESC
            """,
            (username,)
        ).fetchall()

    finally:
        db.close()

    return render_template(
        "profile.html",
        profile_user=user,
        posts=posts,
        user=session.get("user")
    )


# LOGOUT
@app.route("/logout")
def logout():
    session.clear()
    return redirect("/")


if __name__ == "__main__":
    app.run(debug=True)
