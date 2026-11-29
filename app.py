# -*- coding: utf-8 -*-

from flask import Flask, render_template, request, redirect, url_for, flash, session
from flask_sqlalchemy import SQLAlchemy
from flask_wtf import CSRFProtect
from datetime import datetime, date
from functools import wraps
from collections import defaultdict, deque
from time import monotonic
from dotenv import load_dotenv
from werkzeug.utils import secure_filename
import os
import json

# ================= CLOUDINARY =================
import cloudinary
import cloudinary.uploader

load_dotenv()

app = Flask(__name__)

# ================= CONFIG =================
SECRET_KEY = os.environ.get("SECRET_KEY")
if not SECRET_KEY:
    if os.environ.get("VERCEL"):
        raise RuntimeError("La variable SECRET_KEY doit être configurée dans Vercel.")
    SECRET_KEY = os.urandom(32).hex()
    print("AVERTISSEMENT: SECRET_KEY temporaire utilisée en développement.")

app.secret_key = SECRET_KEY
app.config.update(
    SESSION_COOKIE_HTTPONLY=True,
    SESSION_COOKIE_SECURE=bool(os.environ.get("VERCEL")),
    SESSION_COOKIE_SAMESITE="Lax",
    PERMANENT_SESSION_LIFETIME=60 * 60 * 8,
    MAX_CONTENT_LENGTH=5 * 1024 * 1024,
)

BAR_TEST_MODE = os.environ.get("BAR_TEST_MODE") == "1"
DATABASE_URL = os.environ.get("DATABASE_URL")
if DATABASE_URL and DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

# La branche de test utilise exclusivement un fichier temporaire isolé.
if BAR_TEST_MODE:
    DATABASE_URL = DATABASE_URL or "sqlite:////tmp/barprestige-test.db"

app.config["SQLALCHEMY_DATABASE_URI"] = DATABASE_URL or "sqlite:///bar.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
    "pool_pre_ping": True,
    "pool_recycle": 300,
}

db = SQLAlchemy(app)
csrf = CSRFProtect()
csrf.init_app(app)

# En production, aucun changement de schéma ou de base n'est exécuté à l'import.
# Les migrations doivent être lancées volontairement sur la base de production.
CODE_ACCES = os.environ.get("BAR_PASSWORD")
if not CODE_ACCES:
    if os.environ.get("VERCEL"):
        raise RuntimeError("La variable BAR_PASSWORD doit être configurée dans Vercel.")
    CODE_ACCES = "1234"
    print("AVERTISSEMENT: code d'accès de développement 1234. À remplacer.")

# ================= CLOUDINARY CONFIG =================
cloudinary.config(
    cloud_name=os.environ.get("CLOUDINARY_CLOUD_NAME"),
    api_key=os.environ.get("CLOUDINARY_API_KEY"),
    api_secret=os.environ.get("CLOUDINARY_API_SECRET"),
    secure=True
)

def upload_to_cloudinary(file, folder="bar_app"):
    """Accepte uniquement les images courantes et les PDF, avec une limite globale."""
    if not file or not file.filename:
        return None

    if BAR_TEST_MODE:
        raise ValueError("Les téléversements sont désactivés sur l'environnement de test.")

    filename = secure_filename(file.filename)
    extension = os.path.splitext(filename)[1].lower()
    allowed = {".jpg", ".jpeg", ".png", ".webp", ".pdf"}
    if extension not in allowed:
        raise ValueError("Format de justificatif non autorisé.")

    resource_type = "raw" if extension == ".pdf" else "image"
    try:
        result = cloudinary.uploader.upload(
            file,
            folder=folder,
            resource_type=resource_type,
            use_filename=False,
            unique_filename=True,
            overwrite=False
        )
        return result.get("secure_url")
    except Exception:
        app.logger.exception("Échec de l'envoi du justificatif")
        raise ValueError("Le justificatif n'a pas pu être envoyé.")


# ================= PRODUITS =================
PRODUITS = {
    "🔵 BIÈRES BOUTEILLES": [
        ("Heineken", 1500), ("Libs 65", 1400), ("Libs 33", 1000),
        ("Grande Heineken 60cl", 1500), ("Grande Guinness 60cl", 1300),
        ("Life 60cl", 1200), ("Star 60cl", 1200), ("Goldberg 60cl", 1100),
        ("Trophy 60cl", 1200), ("Petit Life 45cl", 1000), ("Beaufort 33cl", 1000),
        ("Beaufort 50cl", 1600), ("Doppel 50cl", 1600), ("Castel 50cl", 1600),
        ("Béninoise 65cl", 1750), ("Flag 65cl", 1750), ("Béninoise 33cl", 1000)
    ],
    "🟡 BIÈRES CANNETTES": [
        ("Faxe", 1300), ("Vody", 1200), ("Bullet", 1200),
        ("Bière en boîte", 1000), ("Bière B Nigeria", 900),
        ("Corelli Forte", 1200), ("Corelli Lager", 1000), ("Guinness 44cl", 1300)
    ],
    "🟢 CANNETTES & SUCRERIES": [
        ("Sucrerie cannette", 500), ("XXL 33cl", 1000), ("Energy", 1000),
        ("Eau minérale", 400), ("Sucrerie bouteille", 600), ("Tonic bidon", 300)
    ],
    "🟣 LIQUEURS": [
        ("Espéron complet", 5000), ("Act Bitters petit", 500), ("Act Bitters grand", 1000),
        ("Black Conso", 1200), ("Red Label Conso", 800), ("Gin Gordon Conso", 800),
        ("Gin Bony Conso", 250), ("Espéron Conso", 250), ("Gin complet", 5000),
        ("Action sachet", 250)
    ],
    "🔴 VINS": [
        ("Château France", 1350), ("Vin rouge Baron", 6000), ("Mousseux & Blanc", 6000),
        ("JP Chenet grand", 7000), ("JP Chenet petit", 5000), ("Martenellis", 5000),
        ("Petit Chêne", 3000), ("Petit Château", 700)
    ]
}


# ================= MODELS =================
class RapportCaisse(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    date_fiche = db.Column(db.Date)
    nom_caissiere = db.Column(db.String(100))
    recette_totale = db.Column(db.Integer, default=0)
    total_versements = db.Column(db.Integer, default=0)
    total_depenses = db.Column(db.Integer, default=0)
    biere_coulee = db.Column(db.Integer, default=0)
    facture_impayee = db.Column(db.Integer, default=0)
    manquant = db.Column(db.Integer, default=0)
    details_json = db.Column(db.Text, nullable=True)
    justificatif_url = db.Column(db.String(500), nullable=True)

    @property
    def depense(self):
        return self.total_depenses or 0

    @property
    def versement(self):
        return self.total_versements or 0


# Initialisation autorisée uniquement dans l'environnement de test isolé,
# après déclaration de tous les modèles SQLAlchemy.
if BAR_TEST_MODE:
    with app.app_context():
        db.create_all()


# ================= OUTILS =================
def convertir_entier(valeur, champ="valeur"):
    """Convertit strictement un entier positif ou nul, sans masquer les erreurs."""
    if valeur is None or str(valeur).strip() == "":
        return 0
    texte = str(valeur).strip()
    if not texte.isdigit():
        raise ValueError(f"Le champ « {champ} » doit être un nombre entier positif.")
    nombre = int(texte)
    if nombre > 1_000_000_000:
        raise ValueError(f"Le champ « {champ} » dépasse la limite autorisée.")
    return nombre


# Protection anti-brute-force légère, adaptée aux instances persistantes.
# En environnement serverless, compléter avec une protection WAF/edge.
_TENTATIVES_CONNEXION = defaultdict(deque)
def connexion_bloquee(ip):
    maintenant = monotonic()
    tentatives = _TENTATIVES_CONNEXION[ip]
    while tentatives and maintenant - tentatives[0] > 900:
        tentatives.popleft()
    return len(tentatives) >= 5

def enregistrer_echec(ip):
    _TENTATIVES_CONNEXION[ip].append(monotonic())


# ================= AUTH =================
def login_required(f):
    @wraps(f)
    def wrap(*args, **kwargs):
        if not session.get("auth"):
            return redirect(url_for("accueil"))
        return f(*args, **kwargs)
    return wrap


# ================= ROUTES =================
@app.route("/")
def index():
    return redirect(url_for("accueil"))


@app.route("/accueil", methods=["GET", "POST"])
def accueil():
    if request.method == "POST":
        ip = request.headers.get("X-Forwarded-For", request.remote_addr or "inconnu").split(",")[0].strip()
        if connexion_bloquee(ip):
            flash("Trop de tentatives. Réessayez dans 15 minutes.")
            return render_template("accueil.html"), 429
        if request.form.get("BAR_PASSWORD", "") == CODE_ACCES:
            _TENTATIVES_CONNEXION.pop(ip, None)
            session.clear()
            session["auth"] = True
            session.permanent = True
            return redirect(url_for("dashboard"))
        enregistrer_echec(ip)
        flash("Mot de passe incorrect")
    return render_template("accueil.html")
    

@app.route("/dashboard")
@login_required
def dashboard():
    fiches = RapportCaisse.query.order_by(RapportCaisse.date_fiche.desc()).all()
    
    total_recettes = sum(f.recette_totale or 0 for f in fiches)
    total_depenses = sum(f.total_depenses or 0 for f in fiches)
    total_versements = sum(f.total_versements or 0 for f in fiches)
    total_manquant = sum(f.manquant or 0 for f in fiches)
    total_impayes = sum(f.facture_impayee or 0 for f in fiches)
    total_biere = sum(f.biere_coulee or 0 for f in fiches)
    benefice_net = total_recettes - total_depenses - total_manquant

    return render_template(
        "dashboard.html",
        fiches=fiches,
        total_recettes=total_recettes,
        total_depenses=total_depenses,
        total_versements=total_versements,
        total_manquant=total_manquant,
        total_impayes=total_impayes,
        total_biere=total_biere,
        benefice_net=benefice_net
    )


@app.route("/saisie", methods=["GET", "POST"])
@login_required
def saisie():
    date_du_jour = date.today().isoformat()

    if request.method == "POST":
        try:
            date_fiche_form = request.form.get("date_fiche", "").strip()
            nom_caissiere = " ".join(request.form.get("nom_caissiere", "").split())
            if not nom_caissiere or len(nom_caissiere) > 100:
                raise ValueError("Le nom de la caissière est obligatoire et limité à 100 caractères.")
            date_fiche = datetime.strptime(date_fiche_form, "%Y-%m-%d").date()

            depense = convertir_entier(request.form.get("depense"), "dépense")
            facture_impayee = convertir_entier(request.form.get("facture_impayee"), "facture impayée")
            biere_coulee = convertir_entier(request.form.get("biere_coulee"), "bière coulée")
            versement = convertir_entier(request.form.get("versement"), "versement")

            # Upload Cloudinary
            justificatif_file = request.files.get("justificatif")
            justificatif_url = upload_to_cloudinary(justificatif_file, folder="bar_app/justificatifs")

            details = []
            recette_totale = 0

            for categorie, liste in PRODUITS.items():
                for produit, prix in liste:
                    slug = produit.replace(" ", "_")
                    initial = convertir_entier(request.form.get(f"initial_{slug}"), f"stock initial {produit}")
                    dotation = convertir_entier(request.form.get(f"dotation_{slug}"), f"dotation {produit}")
                    decharge = convertir_entier(request.form.get(f"decharge_{slug}"), f"décharge {produit}")

                    total = initial + dotation
                    if decharge > total:
                        raise ValueError(f"La décharge de « {produit} » dépasse le stock disponible ({total}).")
                    vendus = total - decharge
                    prix_total = vendus * prix

                    recette_totale += prix_total
                    details.append({
                        "categorie": categorie,
                        "produit": produit,
                        "prix": prix,
                        "initial": initial,
                        "dotation": dotation,
                        "total": total,
                        "decharge": decharge,
                        "vendus": vendus,
                        "prix_total": prix_total
                    })

            manquant = recette_totale - depense - facture_impayee - biere_coulee - versement

            nouvelle_fiche = RapportCaisse(
                date_fiche=date_fiche,
                nom_caissiere=nom_caissiere,
                recette_totale=recette_totale,
                total_depenses=depense,
                facture_impayee=facture_impayee,
                biere_coulee=biere_coulee,
                total_versements=versement,
                manquant=manquant,
                details_json=json.dumps(details, ensure_ascii=False),
                justificatif_url=justificatif_url
            )

            db.session.add(nouvelle_fiche)
            db.session.commit()
            return redirect(url_for("historique"))

        except ValueError as e:
            db.session.rollback()
            flash(str(e))
            return render_template("saisie.html", produits=PRODUITS, date_du_jour=date_du_jour), 400
        except Exception:
            db.session.rollback()
            app.logger.exception("Erreur technique pendant l'enregistrement d'une fiche")
            flash("Une erreur technique est survenue. Aucune fiche n'a été enregistrée.")
            return render_template("saisie.html", produits=PRODUITS, date_du_jour=date_du_jour), 500

    return render_template("saisie.html", produits=PRODUITS, date_du_jour=date_du_jour)


@app.route("/historique")
@login_required
def historique():
    fiches = RapportCaisse.query.order_by(RapportCaisse.date_fiche.desc()).all()
    for fiche in fiches:
        if fiche.details_json:
            try:
                fiche.details = json.loads(fiche.details_json)
            except Exception:
                fiche.details = []
        else:
            fiche.details = []
    return render_template("historique.html", fiches=fiches)


@app.route("/supprimer/<int:fiche_id>", methods=["POST"])
@login_required
def supprimer_fiche(fiche_id):
    password_saisi = request.form.get("password_suppression")
    if password_saisi != CODE_ACCES:
        flash("Mot de passe incorrect. Suppression annulée.")
        return redirect(url_for("historique"))

    fiche = RapportCaisse.query.get_or_404(fiche_id)
    db.session.delete(fiche)
    db.session.commit()
    flash("La fiche a été supprimée avec succès.")
    return redirect(url_for("historique"))

@app.after_request
def ajouter_entetes_securite(response):
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("Permissions-Policy", "camera=(), microphone=(), geolocation=()")
    if request.is_secure or os.environ.get("VERCEL"):
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


@app.route("/logout", methods=["GET", "POST"])
def logout():
    session.clear()
    return redirect(url_for("accueil"))


# ================= RUN =================
if __name__ == "__main__":
    with app.app_context():
        db.create_all()  # Développement local uniquement.
    app.run(debug=False)