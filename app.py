# -*- coding: utf-8 -*-

from flask import Flask, render_template, request, redirect, url_for, flash, session
from flask_sqlalchemy import SQLAlchemy
from flask_wtf import CSRFProtect
from datetime import datetime, date
from functools import wraps
from dotenv import load_dotenv
import os
import json

# ================= CLOUDINARY =================
import cloudinary
import cloudinary.uploader

load_dotenv()

app = Flask(__name__)

# ================= CONFIG =================
app.secret_key = os.environ.get("SECRET_KEY", "secret")

DATABASE_URL = os.environ.get("DATABASE_URL")
if DATABASE_URL and DATABASE_URL.startswith("postgres://"):
    DATABASE_URL = DATABASE_URL.replace("postgres://", "postgresql://", 1)

app.config["SQLALCHEMY_DATABASE_URI"] = DATABASE_URL or "sqlite:///bar.db"
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
app.config["SQLALCHEMY_ENGINE_OPTIONS"] = {
    "pool_pre_ping": True,
    "pool_recycle": 300,
}

db = SQLAlchemy(app)
csrf = CSRFProtect()
csrf.init_app(app)

# CRÉATION AUTOMATIQUE DES TABLES SUR VERCEL
with app.app_context():
    try:
        db.create_all()
    except Exception as e:
        print("Erreur lors de la création des tables:", e)

CODE_ACCES = os.environ.get("BAR_PASSWORD", "1234")

# ================= CLOUDINARY CONFIG =================
cloudinary.config(
    cloud_name=os.environ.get("CLOUDINARY_CLOUD_NAME"),
    api_key=os.environ.get("CLOUDINARY_API_KEY"),
    api_secret=os.environ.get("CLOUDINARY_API_SECRET"),
    secure=True
)

def upload_to_cloudinary(file, folder="bar_app"):
    """Upload une image ou un PDF vers Cloudinary"""
    if not file or file.filename == "":
        return None
    try:
        result = cloudinary.uploader.upload(
            file,
            folder=folder,
            resource_type="auto",
            use_filename=True,
            unique_filename=True
        )
        return result.get("secure_url")
    except Exception as e:
        print("Erreur upload Cloudinary:", e)
        return None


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


# ================= OUTILS =================
def convertir_entier(valeur):
    try:
        if valeur is None or valeur == "":
            return 0
        return int(valeur)
    except ValueError:
        return 0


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
        if request.form.get("BAR_PASSWORD") == CODE_ACCES:
            session["auth"] = True
            return redirect(url_for("dashboard"))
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
            date_fiche_form = request.form.get("date_fiche")
            nom_caissiere = request.form.get("nom_caissiere")
            date_fiche = datetime.strptime(date_fiche_form, "%Y-%m-%d").date()

            depense = convertir_entier(request.form.get("depense"))
            facture_impayee = convertir_entier(request.form.get("facture_impayee"))
            biere_coulee = convertir_entier(request.form.get("biere_coulee"))
            versement = convertir_entier(request.form.get("versement"))

            # Upload Cloudinary
            justificatif_file = request.files.get("justificatif")
            justificatif_url = upload_to_cloudinary(justificatif_file, folder="bar_app/justificatifs")

            details = []
            recette_totale = 0

            for categorie, liste in PRODUITS.items():
                for produit, prix in liste:
                    slug = produit.replace(" ", "_")
                    initial = convertir_entier(request.form.get(f"initial_{slug}"))
                    dotation = convertir_entier(request.form.get(f"dotation_{slug}"))
                    decharge = convertir_entier(request.form.get(f"decharge_{slug}"))

                    total = initial + dotation
                    if decharge > total:
                        vendus = 0
                        prix_total = 0
                    else:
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

        except Exception as e:
            db.session.rollback()
            return f"<b>Erreur technique lors de l'enregistrement :</b> {str(e)}", 500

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

@app.route("/logout")
def logout():
    session.clear()
    return redirect(url_for("accueil"))


# ================= RUN =================
if __name__ == "__main__":
    with app.app_context():
        db.create_all()
    app.run(debug=True)