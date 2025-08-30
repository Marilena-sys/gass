from flask import Flask, render_template, url_for, redirect, request, flash, jsonify, session, send_from_directory
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin, login_user, LoginManager, login_required, logout_user, current_user
from flask_wtf import FlaskForm
from wtforms import DateField, BooleanField, HiddenField, IntegerField, StringField, PasswordField, SubmitField, FloatField, TelField, EmailField, TextAreaField, DecimalField, SelectField
from wtforms.validators import InputRequired, Length, ValidationError, Email, DataRequired, Optional, NumberRange, URL, EqualTo
from flask_wtf.file import FileField, FileAllowed
from flask_bcrypt import Bcrypt
import csv
import sqlite3 # Mantenuto per compatibilità fallback
from datetime import datetime, timedelta 
import stripe # Per la funzionalità di pagamento
import pywhatkit # Per la funzionalità WhatsApp
from sqlalchemy import ForeignKey, Numeric, text, desc 
from werkzeug.utils import secure_filename
import os
from io import TextIOWrapper # Necessario per leggere il file CSV caricato come testo
from sqlalchemy import or_
from decimal import Decimal
from collections import defaultdict
from flask_mail import Mail, Message
from itsdangerous import URLSafeTimedSerializer
from wtforms import SelectMultipleField
from wtforms.widgets import CheckboxInput, ListWidget
from flask import Response # Aggiunto per ritornare il PDF
# Importazioni per PDF con ReportLab
from reportlab.lib.pagesizes import letter
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib import colors
from reportlab.lib.units import inch
import io # Per la generazione del PDF in memoria
from reportlab.lib.enums import TA_CENTER, TA_LEFT
from reportlab.lib.styles import ParagraphStyle
from sqlalchemy import ForeignKey, Numeric, text, desc, or_, and_
import requests # Per le richieste HTTP
from bs4 import BeautifulSoup # Per l'analisi HTML


app = Flask(__name__)

# Variabili d'ambiente per il deploy
app.config['SECRET_KEY'] = os.environ.get('SECRET_KEY', 'thisisasecretkey')
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', 'mysql+pymysql://gasuser:gasstation@localhost/gasstation')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['SQLALCHEMY_ECHO'] = False

# Configurazione MAIL
app.config['MAIL_SERVER'] = 'smtp.gmail.com'
app.config['MAIL_PORT'] = 587
app.config['MAIL_USE_TLS'] = True
app.config['MAIL_USERNAME'] = os.environ.get('MAIL_USERNAME')
app.config['MAIL_PASSWORD'] = os.environ.get('MAIL_PASSWORD')
mail = Mail(app)




# Configurazione del server per URL esterni (es. per link WhatsApp)
app.config['SERVER_NAME'] = os.environ.get('SERVER_NAME', '127.0.0.1:5000')
app.config['PREFERRED_URL_SCHEME'] = os.environ.get('PREFERRED_URL_SCHEME', 'http')

db = SQLAlchemy(app)
bcrypt = Bcrypt(app)

app.config['MAIL_DEFAULT_SENDER'] = 'chiccomarilena@gmail.com'


mail = Mail(app)
serializer = URLSafeTimedSerializer(app.config['SECRET_KEY'])

app.config['UPLOAD_FOLDER'] = os.path.join(os.path.abspath(os.path.dirname(__file__)),'static', 'img', 'profiles')
if not os.path.exists(app.config['UPLOAD_FOLDER']):
    os.makedirs(app.config['UPLOAD_FOLDER'])
app.config['ALLOWED_EXTENSIONS'] = {'png', 'jpg', 'jpeg', 'gif'}

CSV_UPLOAD_FOLDER = 'uploads'
if not os.path.exists(CSV_UPLOAD_FOLDER):
    os.makedirs(CSV_UPLOAD_FOLDER)
app.config['CSV_UPLOAD_FOLDER'] = CSV_UPLOAD_FOLDER

SCRAPING_CONFIG_FORNITORE_1 = {
    'fornitore_id': 1, # L'ID del fornitore a cui si applica questa configurazione di scraping
    'selector': 'max', # Questo è il nome dell'attributo DOM (es. <div max="123">) o il selettore CSS (es. #MAX).
                       # Dato che cerchiamo un attributo 'max', lo lascio così per il momento.
                       # Se il valore è tra doppie virgolette in un attributo, useremo 'max' come attributo da cercare.
                       # Esempio: <div max="100"> -> 'selector': 'max'
                       # Esempio: <span id="stock">50</span> -> 'selector': '#stock'
}

SHOP_ENABLED = True # Imposta a False per disabilitare lo shop e le operazioni del carrello
# Imposta il numero massimo di prodotti per articolo nel carrello.
# Se -1, non c'è limite. Se un numero positivo, è il limite massimo.
MAX_QUANTITY_IN_CART = 2 # Puoi cambiarlo a -1 per nessun limite, o a un altro numero (es. 50)
# Imposta il valore massimo della spesa totale per poter procedere al checkout.
# Se -1, non c'è limite.
MAX_TOTAL_PRICE = 25
# Aggiungi all'inizio del file app.py (dopo le altre costanti)
CONTRIBUTO_SPESA = 1.5 # Contributo aggiuntivo per ogni spesa. -1 per disattivare.
QUOTA_ASSOCIATIVA_MENSILE = 5.00 # Quota mensile addebitata sulla prima spesa del mese. -1 per disattivare.


def allowed_file(filename):
    return '.' in filename and \
            filename.rsplit('.', 1)[1].lower() in app.config['ALLOWED_EXTENSIONS']

login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = "login"

@login_manager.user_loader
def load_user(user_id):
    return User.query.get(int(user_id))

@app.route('/static/<path:filename>')
def serve_static(filename):
    return send_from_directory('static', filename, cache_timeout=0)


# --- Definizioni dei Modelli SQLAlchemy ---

# SPOSTATO QUI: La classe Variazioni deve essere definita prima di Prodotto
class Variazioni(db.Model):
    __tablename__ = 'variazioni'
    
    id = db.Column(db.Integer, primary_key=True)
    data = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)
    utente_id = db.Column(db.Integer, ForeignKey('user.id'), nullable=False)
    tabella = db.Column(db.String(50), nullable=False)
    campo = db.Column(db.String(50), nullable=False)
    vecchio_valore = db.Column(db.Text)
    nuovo_valore = db.Column(db.Text)
    id_prodotto = db.Column(db.Integer, ForeignKey('prodotto.id'), nullable=True) 
    
    utente = db.relationship('User', backref='variazioni')
    # La relazione 'prodotto' viene ora gestita da Prodotto.variazioni_prodotto

class Prodotto(db.Model):
    __tablename__ = 'prodotto'
    
    id = db.Column(db.Integer, primary_key=True)
    codice_articolo = db.Column(db.String(20), nullable=False, unique=True)
    descrizione = db.Column(db.String(100), nullable=False)
    prezzo = db.Column(Numeric(10, 2), nullable=False)
    prezzo_un = db.Column(db.String(20))
    cod_fornitore = db.Column(db.Integer, ForeignKey("fornitori.id"), nullable=False)
    brand = db.Column(db.String(50))
    categoria = db.Column(db.String(50))
    badge = db.Column(db.String(50))
    volantino = db.Column(db.String(50))
    disponibilita = db.Column(db.Integer, default=0)
    url_immagine = db.Column(db.String(255))
    url_prodotto_fornitore = db.Column(db.String(255))
    
    fornitore = db.relationship("Fornitore", back_populates="prodotti")
    carrello_items = db.relationship('Carrello', back_populates='prodotto')
    
    # MODIFICA QUI: Aggiunto order_by alla relazione per le variazioni
    # Ora Variazioni.data è correttamente accessibile perché Variazioni è definita
    variazioni_prodotto = db.relationship('Variazioni', backref='prodotto', order_by=desc(Variazioni.data))
  
    def __repr__(self):
        return f'<Prodotto {self.codice_articolo}>'
    
class MultiCheckboxField(SelectMultipleField):
    widget = ListWidget(prefix_label=False)
    option_widget = CheckboxInput()

class Fornitore(db.Model):
    __tablename__ = 'fornitori'
    
    id = db.Column(db.Integer, primary_key=True)
    ragionesociale = db.Column(db.String(50), nullable=False)
    indirizzo = db.Column(db.String(100), nullable=False)
    cap = db.Column(db.String(5), nullable=False)
    piva = db.Column(db.String(16), nullable=False)
    telefono = db.Column(db.String(12))
    giorni_consegna = db.Column(db.String(20), default='') # Es. "0,1,2" per Lun, Mar, Mer (numeri dei giorni della settimana)
    ordine_entro_giorni = db.Column(db.Integer, default=1) # NUOVO CAMPO: giorni di preavviso minimo per l'ordine
    
    prodotti = db.relationship("Prodotto", back_populates="fornitore", cascade="all, delete-orphan")

class Indirizzo(db.Model):
    __tablename__ = 'indirizzi'
    
    id = db.Column(db.Integer, primary_key=True)
    utente_id = db.Column(db.Integer, ForeignKey('user.id'), nullable=False)
    via = db.Column(db.String(200), nullable=False)
    civico = db.Column(db.String(10))
    citta = db.Column(db.String(50), nullable=False)
    provincia = db.Column(db.String(50), nullable=False)
    cap = db.Column(db.String(10), nullable=False)
    paese = db.Column(db.String(50), default="Italia")
    is_principale = db.Column(db.Boolean, default=False)
    
    utente = db.relationship("User", back_populates="indirizzi")

class Coupon(db.Model):
    __tablename__ = 'coupon'
    
    id = db.Column(db.Integer, primary_key=True)
    hash_coupon = db.Column(db.String(20), nullable=False, unique=True) # AGGIUNTO unique=True
    utente_id = db.Column(db.Integer, ForeignKey('user.id'), nullable=False)
    importo = db.Column(Numeric(10, 2), nullable=False)
    data_emissione = db.Column(db.DateTime, default=datetime.now)
    data_scadenza = db.Column(db.DateTime)
    riferimento = db.Column(db.String(50))
    usato = db.Column(db.Boolean, default=False)
    
    utente = db.relationship("User", back_populates="coupon")

class User(db.Model, UserMixin):
    __tablename__ = 'user'
    
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(50), nullable=False, unique=True)
    password = db.Column(db.String(255), nullable=False)
    ruolo = db.Column(db.String(20), default="user")
    nome_completo = db.Column(db.String(100))
    telefono = db.Column(db.String(20))
    email = db.Column(db.String(50))
    immagine_profilo = db.Column(db.String(255), default='default_user.png')
    negozio_id = db.Column(db.Integer, db.ForeignKey('negozio.id'))
    indirizzi = db.relationship("Indirizzo", back_populates="utente", cascade="all, delete-orphan")
    coupon = db.relationship('Coupon', back_populates='utente', cascade='all, delete-orphan')
    carrello = db.relationship('Carrello', back_populates='utente', cascade='all, delete-orphan')
    iscritto = db.Column(db.Boolean, default=False)
    
    negozio = db.relationship("Negozio", back_populates="utenti")
    
    @property
    def is_admin(self):
        return self.ruolo == "admin"
        
class Negozio(db.Model):
    __tablename__ = "negozio"
    __table_args__ = {'extend_existing': True}
    
    id = db.Column(db.Integer, primary_key=True)
    nome_negozio = db.Column(db.String(30), nullable=False)
    indirizzo_negozio = db.Column(db.String(55), nullable=False)
    cap = db.Column(db.String(5), nullable=False)
    referente = db.Column(db.String(55), nullable=False)
    telefono = db.Column(db.String(20), nullable=False)
    
    utenti = db.relationship("User", back_populates="negozio")

class Carrello(db.Model):
    __tablename__ = 'carrello'
    
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, ForeignKey('user.id'), nullable=False)
    codice_articolo = db.Column(db.String(20), ForeignKey('prodotto.codice_articolo'), nullable=False)
    quantita = db.Column(Numeric(10, 2), nullable=False)
    prezzo = db.Column(Numeric(10, 2), nullable=False)
    data = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    inviato = db.Column(db.Boolean, default=False)
    
    prodotto = db.relationship('Prodotto', back_populates='carrello_items')
    utente = db.relationship('User', back_populates='carrello')
    
    def __repr__(self):
        return f'<Carrello {self.id}>'
    
# Aggiungi questi due modelli in app.py

class AdminUserForm(FlaskForm):
    id = HiddenField() # Per la modifica
    username = StringField('Username', validators=[DataRequired(), Length(min=4, max=50)])
    email = EmailField('Email', validators=[DataRequired(), Email()])
    telefono = TelField('Telefono', validators=[DataRequired()])
    # Il campo password è obbligatorio solo per la creazione, opzionale per la modifica
    password = PasswordField('Password (lascia vuoto per non modificare)', validators=[Optional(), Length(min=8)]) 
    ruolo = SelectField('Ruolo', choices=[('user', 'Utente Standard'), ('admin', 'Amministratore')], validators=[DataRequired()])
    negozio_id = SelectField('Punto Ritiro Preferito', coerce=int, validators=[Optional()]) # Opzionale per utenti senza negozio
    iscritto = BooleanField('Registrazione Completa (salta verifica 2 fasi)') # Per la gestione admin
    immagine_profilo = FileField('Immagine Profilo', validators=[FileAllowed(['jpg', 'png', 'jpeg', 'gif'], 'Solo immagini!')])
    submit = SubmitField('Salva Utente')

    def __init__(self, *args, **kwargs):
        super(AdminUserForm, self).__init__(*args, **kwargs)
        # Popola le scelte per il campo negozio_id
        negozi = Negozio.query.order_by(Negozio.nome_negozio).all()
        self.negozio_id.choices = [(0, 'Nessuno')] + [(n.id, n.nome_negozio) for n in negozi]

class AdminCouponForm(FlaskForm):
    id = HiddenField() # Per la modifica
    hash_coupon = StringField('Codice Coupon', validators=[DataRequired(), Length(max=20)])
    # Modificato coerce per gestire valori vuoti. Se x è vuoto, ritorna None. Altrimenti, converte in int.
    utente_id = SelectField('Utente Associato', coerce=lambda x: int(x) if x else None, validators=[DataRequired()])
    importo = DecimalField('Importo (€)', validators=[DataRequired(), NumberRange(min=Decimal('0.01'))])
    data_emissione = StringField('Data di Emissione', render_kw={'readonly': True}) # Visualizzazione (solo lettura)
    data_scadenza = DateField('Data di Scadenza', validators=[DataRequired()]) # Input per la modifica
    riferimento = StringField('Riferimento', validators=[Optional(), Length(max=50)])
    usato = BooleanField('Usato')
    submit = SubmitField('Salva Coupon')

    def __init__(self, *args, **kwargs):
        super(AdminCouponForm, self).__init__(*args, **kwargs)
        self.utente_id.choices = [(u.id, u.username) for u in User.query.order_by(User.username).all()]
        self.utente_id.choices.insert(0, ('', '--- Seleziona Utente ---')) # Placeholder con valore vuoto per DataRequired

class CarrelloForm(FlaskForm):
    id = HiddenField() 
    codice_articolo = StringField('Codice Articolo', validators=[DataRequired()])
    quantita = DecimalField('Quantità', validators=[DataRequired(), NumberRange(min=Decimal('0.01'))])
    submit = SubmitField('Salva Prodotto nel Carrello')

class Ordine_int(db.Model):
    __tablename__ = 'ordine_int'
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    data = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    totale_lordo = db.Column(db.Numeric(10, 2), nullable=False)
    contributo_spesa = db.Column(db.Numeric(10, 2), nullable=True)
    quota_associativa_mensile = db.Column(db.Numeric(10, 2), nullable=True)
    totale_finale = db.Column(db.Numeric(10, 2), nullable=False)
    pagato = db.Column(db.Boolean, default=False)
    consegnato = db.Column(db.Boolean, default=False)
    payment_method = db.Column(db.String(50), nullable=False) 
    
    dettagli = db.relationship('Ordine_det', backref='intestazione', lazy=True, cascade="all, delete-orphan") 
    user = db.relationship('User', backref='ordini_int', lazy=True) # Assicurati che questa relazione esista


    
class Ordine_det(db.Model):
    __tablename__ = 'ordine_det'
    id = db.Column(db.Integer, primary_key=True)
    id_intestazione = db.Column(db.Integer, db.ForeignKey('ordine_int.id'), nullable=False)
    prodotto_id = db.Column(db.Integer, db.ForeignKey('prodotto.id'), nullable=False)
    codice_articolo = db.Column(db.String(255), nullable=False)
    quantita = db.Column(db.Integer, nullable=False)
    prezzo_unitario = db.Column(db.Numeric(10, 2), nullable=False)
    ricevuto = db.Column(db.Boolean, default=False)
    consegnato = db.Column(db.Boolean, default=False)

    product = db.relationship('Prodotto', lazy=True) # Assicurati che questa relazione esista

# --- Definizioni dei Form Flask-WTF ---
class ApplyCouponForm(FlaskForm):
    coupon_code = StringField('Codice Coupon', validators=[DataRequired(), Length(max=20)])
    submit = SubmitField('Applica Coupon')

class AdminOrderForm(FlaskForm):
    id = HiddenField()
    user_id = SelectField('Utente', coerce=int, validators=[DataRequired()])
    data = StringField('Data Ordine', render_kw={'readonly': True})
    totale_lordo = StringField('Totale Lordo', render_kw={'readonly': True})
    contributo_spesa = StringField('Contributo Spesa', render_kw={'readonly': True})
    quota_associativa_mensile = StringField('Quota Associativa Mensile', render_kw={'readonly': True})
    totale_finale = StringField('Totale Finale', render_kw={'readonly': True})
    pagato = BooleanField('Pagato')
    consegnato = BooleanField('Consegnato')
    payment_method = StringField('Metodo di Pagamento', render_kw={'readonly': True})
    submit = SubmitField('Aggiorna Ordine')

    def __init__(self, *args, **kwargs):
        super(AdminOrderForm, self).__init__(*args, **kwargs)
        # Popola le scelte per il campo user_id all'inizializzazione
        self.user_id.choices = [(u.id, u.username) for u in User.query.order_by(User.username).all()]

class FornitoreForm(FlaskForm):
    id = HiddenField() 
    ragionesociale = StringField('Ragione Sociale', validators=[DataRequired(), Length(min=2, max=50)])
    indirizzo = StringField('Indirizzo', validators=[DataRequired(), Length(min=2, max=100)])
    cap = StringField('CAP', validators=[DataRequired(), Length(min=5, max=5)])
    piva = StringField('Partita IVA', validators=[DataRequired(), Length(min=11, max=16)])
    telefono = StringField('Telefono', validators=[Optional(), Length(max=12)])
    giorni_consegna = MultiCheckboxField('Giorni di Consegna', choices=[
        ('0', 'Lunedì'), ('1', 'Martedì'), ('2', 'Mercoledì'),
        ('3', 'Giovedì'), ('4', 'Venerdì'), ('5', 'Sabato'), ('6', 'Domenica')
    ])
    ordine_entro_giorni = IntegerField('Preavviso Ordine (giorni)', validators=[DataRequired(), NumberRange(min=0)], default=1) # NUOVO CAMPO
    submit = SubmitField('Salva Fornitore')
    

class RegisterForm(FlaskForm):
    username = StringField(validators=[DataRequired()], render_kw={"placeholder": "Username"})
    email = EmailField('Email', validators=[DataRequired(), Email()], render_kw={"placeholder": "Email"})
    telefono = TelField('Numero di Telefono', validators=[DataRequired()], render_kw={"placeholder": "Numero di telefono"})
    submit = SubmitField('Procedi con la verifica')
    
    def validate_username(self, username):
        existing_user_username = User.query.filter_by(username=username.data).first()
        if existing_user_username:
            raise ValidationError("Questo username già esiste. Per piacere scegline uno diverso!!")

class CsvUploadForm(FlaskForm):
    csv_file = FileField('Seleziona file CSV:', validators=[DataRequired(), FileAllowed(['csv'], 'Solo file CSV!')])
    cod_fornitore = SelectField('Seleziona Fornitore', coerce=int, validators=[DataRequired()])
    submit = SubmitField('Carica e Aggiorna Anagrafica')

    def __init__(self, *args, **kwargs):
        super(CsvUploadForm, self).__init__(*args, **kwargs)
        self.cod_fornitore.choices = [(f.id, f.ragionesociale) for f in Fornitore.query.order_by(Fornitore.ragionesociale).all()]
        self.cod_fornitore.choices.insert(0, (0, '--- Seleziona un fornitore ---'))

class LoginForm(FlaskForm):
    username = StringField(validators=[InputRequired(), Length(min=4, max=50)], render_kw={"placeholder": "Username"})
    password = PasswordField(validators=[InputRequired(), Length(min=4, max=255)], render_kw={"placeholder": "Password"})
    submit = SubmitField("Login")
    
class ProductForm(FlaskForm):
    id = HiddenField()
    codice_articolo = StringField('Codice Articolo', validators=[DataRequired(), Length(max=50)])
    descrizione = TextAreaField('Descrizione', validators=[DataRequired(), Length(max=500)])
    prezzo = FloatField('Prezzo', validators=[DataRequired(), NumberRange(min=0.01)])
    prezzo_un = StringField('Prezzo per Unità/Misura', validators=[Length(max=50), Optional()])
    cod_fornitore = SelectField('Fornitore', coerce=int, validators=[DataRequired()])
    brand = StringField('Brand', validators=[Length(max=100), Optional()])
    categoria = StringField('Categoria', validators=[DataRequired(), Length(max=100)])
    badge = StringField('Badge', validators=[Length(max=50), Optional()])
    volantino = StringField('Volantino', validators=[Length(max=50), Optional()])
    disponibilita = StringField('Disponibilità', validators=[Length(max=50), Optional()])
    url_prodotto_fornitore = StringField('URL Prodotto Fornitore', validators=[Length(max=200), Optional()])
    url_immagine = FileField('URL Immagine', validators=[Optional(), FileAllowed(['jpg', 'png', 'jpeg', 'gif'], 'Solo immagini!')])

    
class CompleteProfileForm(FlaskForm):
    nome_completo = StringField('Nome Completo', validators=[DataRequired()])
    telefono = StringField('Telefono', validators=[DataRequired()])
    email = EmailField('Email', validators=[DataRequired(), Email()])
    immagine_profilo = FileField('Immagine Profilo', validators=[FileAllowed(app.config['ALLOWED_EXTENSIONS'], 'Solo immagini!')])
    
    via = StringField('Via', validators=[DataRequired()])
    civico = StringField('Civico', validators=[Optional(), Length(max=10)])
    citta = StringField('Città', validators=[DataRequired()])
    provincia = StringField('Provincia', validators=[DataRequired(), Length(min=2, max=2)])
    cap = StringField('CAP', validators=[DataRequired(), Length(min=5, max=5)])
    
    negozio_id = SelectField('Punto Ritiro', coerce=int)
    submit = SubmitField('Salva Modifiche')
    
    def __init__(self, *args, **kwargs):
        super(CompleteProfileForm, self).__init__(*args, **kwargs)
        self.negozio_id.choices = [(n.id, n.nome_negozio) for n in Negozio.query.all()]
    
def allowed_product_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in {'png', 'jpg', 'jpeg', 'gif'}

def get_default_image_url():
    return url_for('static', filename='img/products/default_product.png')

class CarrelloForm(FlaskForm):
    id = HiddenField() 
    user_id = SelectField('Utente', coerce=int, validators=[DataRequired()])
    codice_articolo = StringField('Codice Articolo', validators=[DataRequired()])
    quantita = DecimalField('Quantità', validators=[DataRequired(), NumberRange(min=Decimal('0.01'))])
    submit = SubmitField('Salva Prodotto nel Carrello')
    
class ForgotPasswordForm(FlaskForm):
    email = EmailField('Email', validators=[DataRequired(), Email()])
    submit = SubmitField('Invia Link di Reset')

# Form per il cambio password
class ResetPasswordForm(FlaskForm):
    password = PasswordField('Nuova Password', validators=[DataRequired(), Length(min=8)])
    confirm_password = PasswordField('Conferma Nuova Password', validators=[DataRequired(), EqualTo('password')])
    submit = SubmitField('Cambia Password')

class CompleteRegistrationForm(FlaskForm):
    nome = StringField('Nome', validators=[DataRequired()])
    cognome = StringField('Cognome', validators=[DataRequired()])
    indirizzo = StringField('Indirizzo', validators=[DataRequired()])
    citta = StringField('Città', validators=[DataRequired()])
    provincia = StringField('Provincia', validators=[DataRequired(), Length(max=2)])
    cap = StringField('CAP', validators=[DataRequired(), Length(min=5, max=5)])
    data_nascita = StringField('Data di Nascita', validators=[DataRequired()])
    password = PasswordField('Crea una Password', validators=[DataRequired(), Length(min=8)])
    confirm_password = PasswordField('Conferma Password', validators=[DataRequired(), EqualTo('password')])
    submit = SubmitField('Completa Registrazione')

def calculate_delivery_date(today_date, delivery_days_str, ordine_entro_giorni):
    """
    Calcola la data di ritiro stimata in base ai giorni di consegna del fornitore
    e al preavviso minimo richiesto per l'ordine (ordine_entro_giorni).
    
    :param today_date: Oggetto datetime.date per la data odierna.
    :param delivery_days_str: Stringa dei giorni di consegna del fornitore (es. "0,1,2").
    :param ordine_entro_giorni: Numero intero che indica i giorni di preavviso minimo.
    :return: Stringa formattata della data di ritiro o "Info non disponibile".
    """
    if not delivery_days_str:
        return "Info non disponibile" 

    delivery_days = []
    try:
        delivery_days = sorted([int(d) for d in delivery_days_str.split(',') if d.strip().isdigit()])
    except ValueError:
        return "Info non disponibile" 

    if not delivery_days:
        return "Info non disponibile"

    # Il preavviso minimo è ordine_entro_giorni.
    # La consegna non può essere prima di `oggi + ordine_entro_giorni` giorni.
    # Inoltre, la consegna deve essere sempre almeno il giorno dopo l'ordine.
    # Quindi, il minimo offset dalla data odierna per la consegna è `max(1, ordine_entro_giorni)`.
    start_offset = max(1, ordine_entro_giorni)

    for offset in range(start_offset, start_offset + 14): # Controlla fino a 14 giorni avanti (due settimane)
        check_date = today_date + timedelta(days=offset)
        check_weekday = check_date.weekday() # 0=Lunedì, 6=Domenica

        if check_weekday in delivery_days:
            # Trovato un giorno di consegna valido
            giorno_settimana_str = check_date.strftime('%A')
            giorni_italiani = {
                'Monday': 'Lunedì', 'Tuesday': 'Martedì', 'Wednesday': 'Mercoledì',
                'Thursday': 'Giovedì', 'Friday': 'Venerdì', 'Saturday': 'Sabato', 'Sunday': 'Domenica'
            }
            mesi_italiani = {
                1: 'Gennaio', 2: 'Febbraio', 3: 'Marzo', 4: 'Aprile',
                5: 'Maggio', 6: 'Giugno', 7: 'Luglio', 8: 'Agosto',
                9: 'Settembre', 10: 'Ottobre', 11: 'Novembre', 12: 'Dicembre'
            }
            
            giorno_settimana_formattato = giorni_italiani.get(giorno_settimana_str, giorno_settimana_str)
            mese_formattato = mesi_italiani.get(check_date.month, '')

            return f"{giorno_settimana_formattato} {check_date.day} {mese_formattato}"
        
    return "Info non disponibile" 

def generate_payment_certificate_pdf(order: Ordine_int, payment_datetime: datetime):
    """
    Genera un PDF con il certificato di pagamento e i dettagli dell'ordine,
    inclusa la data di consegna stimata per ogni prodotto a partire dalla data di pagamento.
    """
    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=letter)
    styles = getSampleStyleSheet()
    elements = []

    # Stili personalizzati per il PDF
    styles.add(ParagraphStyle(name='CenteredTitle', alignment=TA_CENTER, fontSize=20, spaceAfter=14))
    styles.add(ParagraphStyle(name='LeftHeading', alignment=TA_LEFT, fontSize=14, spaceBefore=12, spaceAfter=6, fontName='Helvetica-Bold'))
    styles.add(ParagraphStyle(name='LeftNormal', alignment=TA_LEFT, fontSize=10, spaceAfter=4))
    styles.add(ParagraphStyle(name='TableCaption', alignment=TA_LEFT, fontSize=12, spaceBefore=12, spaceAfter=6, fontName='Helvetica-Bold'))


    # Intestazione del documento
    elements.append(Paragraph("Certificato di Pagamento e Conferma Ordine", styles['CenteredTitle']))
    elements.append(Spacer(1, 0.2 * inch))
    elements.append(Paragraph("Con la presente si attesta che il pagamento per l'ordine è stato ricevuto e l'ordine è ora preso in carico.", styles['LeftNormal']))
    elements.append(Spacer(1, 0.4 * inch))

    # Riepilogo Ordine
    elements.append(Paragraph("Dettagli Generali dell'Ordine:", styles['LeftHeading']))
    elements.append(Paragraph(f"<b>Ordine Numero:</b> {order.id}", styles['LeftNormal']))
    elements.append(Paragraph(f"<b>Data Creazione Ordine:</b> {order.data.strftime('%d/%m/%Y %H:%M:%S')}", styles['LeftNormal']))
    elements.append(Paragraph(f"<b>Data e Ora Pagamento:</b> {payment_datetime.strftime('%d/%m/%Y %H:%M:%S')}", styles['LeftNormal']))
    elements.append(Paragraph(f"<b>Utente:</b> {order.user.username if order.user else 'Utente Sconosciuto'}", styles['LeftNormal']))
    elements.append(Paragraph(f"<b>Metodo di Pagamento:</b> {order.payment_method.capitalize()}", styles['LeftNormal']))
    elements.append(Paragraph(f"<b>Totale Finale Pagato:</b> {order.totale_finale:.2f} €", styles['LeftNormal']))
    elements.append(Spacer(1, 0.4 * inch))

    # Dettagli Prodotti nell'Ordine
    elements.append(Paragraph("Dettaglio Prodotti:", styles['TableCaption']))

    # Preparazione dei dati per la tabella
    # Intestazioni della tabella
    data = [['Codice Articolo', 'Descrizione', 'Quantità', 'Prezzo Unitario', 'Subtotale', 'Data Consegna Stimata']]
    
    # Per ogni dettaglio dell'ordine, calcola la data di consegna stimata
    for item_det in order.dettagli:
        # Recupera il prodotto e il suo fornitore per calcolare la data di consegna
        # Usiamo item_det.product che dovrebbe essere già caricato grazie a joinedload
        product = item_det.product 
        if product and product.fornitore:
            estimated_delivery_date = calculate_delivery_date(
                payment_datetime.date(), # La data di calcolo parte dalla data di pagamento
                product.fornitore.giorni_consegna,
                product.fornitore.ordine_entro_giorni
            )
        else:
            estimated_delivery_date = "Info non disponibile"

        data.append([
            item_det.codice_articolo,
            item_det.product.descrizione if item_det.product else "N/A",
            str(item_det.quantita),
            f"{item_det.prezzo_unitario:.2f} €",
            f"{item_det.quantita * item_det.prezzo_unitario:.2f} €",
            estimated_delivery_date
        ])

    # Stile della tabella
    table_style = TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#212529')), # Darker header
        ('TEXTCOLOR', (0, 0), (-1, 0), colors.whitesmoke),
        ('ALIGN', (0, 0), (-1, -1), 'CENTER'),
        ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
        ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
        ('BOTTOMPADDING', (0, 0), (-1, 0), 12),
        ('BACKGROUND', (0, 1), (-1, -1), colors.HexColor('#F8F9FA')), # Light background for rows
        ('GRID', (0, 0), (-1, -1), 1, colors.HexColor('#DEE2E6')), # Light grid lines
        ('LEFTPADDING', (0,0), (-1,-1), 6),
        ('RIGHTPADDING', (0,0), (-1,-1), 6),
        ('FONTSIZE', (0,1), (-1,-1), 9),
    ])
    
    # Calcola le larghezze delle colonne.
    # L'esempio qui è un punto di partenza, potresti doverle aggiustare
    # in base al contenuto effettivo e alla dimensione della pagina.
    col_widths = [1.2*inch, 2.5*inch, 0.8*inch, 1.0*inch, 1.0*inch, 1.5*inch]
    
    table = Table(data, colWidths=col_widths)
    table.setStyle(table_style)
    elements.append(table)
    elements.append(Spacer(1, 0.4 * inch))
    elements.append(Paragraph("Grazie per il tuo ordine!", styles['LeftNormal']))


    doc.build(elements)
    buffer.seek(0)
    return buffer


# --- ROUTES ---

@app.route('/complete_registration/<token>', methods=['GET', 'POST'])
def complete_registration(token):
    try:
        email = serializer.loads(token, salt='registration-salt', max_age=3600)
        user = User.query.filter_by(email=email).first()
        if not user or user.iscritto:
            raise ValueError('Utente non trovato o già iscritto.')
    except:
        flash('Il link di registrazione è scaduto o non è valido. Riprova la registrazione.', 'danger')
        return redirect(url_for('register'))

    form = CompleteRegistrationForm()
    
    if form.validate_on_submit():
        user.nome = form.nome.data
        user.cognome = form.cognome.data
        user.indirizzo = form.indirizzo.data
        user.citta = form.citta.data
        user.provincia = form.provincia.data
        user.cap = form.cap.data
        user.data_nascita = form.data_nascita.data
        user.password = bcrypt.generate_password_hash(form.password.data).decode('utf-8')
        user.iscritto = True
        
        db.session.commit()
        flash('Registrazione completata con successo! Ora puoi accedere.', 'success')
        return redirect(url_for('login'))

    return render_template('complete_registration.html', form=form)

@app.route('/admin/carrello', methods=['GET', 'POST'])
@login_required
def admin_carrello():
    if not current_user.is_admin:
        flash('Non hai i permessi per accedere a questa pagina.', 'danger')
        return redirect(url_for('dashboard'))

    form = CarrelloForm()
    
    # Popola il campo utente del form con tutti gli utenti
    users = User.query.order_by(User.username).all()
    form.user_id.choices = [(u.id, u.username) for u in users]
    
    if form.validate_on_submit():
        prodotto = Prodotto.query.filter_by(codice_articolo=form.codice_articolo.data).first()
        if not prodotto:
            flash(f"Prodotto con codice articolo '{form.codice_articolo.data}' non trovato.", 'danger')
            return redirect(url_for('admin_carrello'))

        if form.id.data:
            # Modifica di un elemento esistente nel carrello
            elemento_carrello = Carrello.query.get_or_404(form.id.data)
            elemento_carrello.quantita = form.quantita.data
            elemento_carrello.user_id = form.user_id.data
            flash('Quantità aggiornata con successo!', 'success')
        else:
            # Creazione di un nuovo elemento nel carrello
            # Verifica se l'elemento esiste già per l'utente selezionato
            elemento_carrello = Carrello.query.filter_by(user_id=form.user_id.data, codice_articolo=form.codice_articolo.data).first()
            if elemento_carrello:
                elemento_carrello.quantita += form.quantita.data
                flash('Quantità del prodotto aggiunta con successo!', 'success')
            else:
                nuovo_elemento = Carrello(
                    user_id=form.user_id.data,
                    codice_articolo=form.codice_articolo.data,
                    quantita=form.quantita.data,
                    prezzo=prodotto.prezzo 
                )
                db.session.add(nuovo_elemento)
                flash('Prodotto aggiunto al carrello!', 'success')
        
        db.session.commit()
        return redirect(url_for('admin_carrello'))

    # Query per recuperare tutti gli elementi del carrello di tutti gli utenti
    elementi_carrello = db.session.query(Carrello).join(User).order_by(User.username, Carrello.data).all()

    # Raggruppa gli elementi del carrello per utente
    carrelli_per_utente = defaultdict(list)
    for elemento in elementi_carrello:
        carrelli_per_utente[elemento.utente].append(elemento)
    
    return render_template('admin_carrello.html', carrelli_per_utente=carrelli_per_utente, form=form, title='Gestione Carrelli')

@app.route('/admin/carrello/delete/<int:id>', methods=['POST'])
@login_required
def admin_carrello_delete(id):
    if not current_user.is_admin:
        flash('Non hai i permessi per accedere a questa pagina.', 'danger')
        return redirect(url_for('dashboard'))
    
    elemento_carrello = Carrello.query.get_or_404(id)
    db.session.delete(elemento_carrello)
    db.session.commit()
    flash('Elemento rimosso dal carrello.', 'success')
    return redirect(url_for('admin_carrello'))

@app.route('/mostra_carrello')
@login_required
def mostra_carrello():
    prodotti = db.session.query(Carrello, Prodotto.descrizione, Prodotto.url_immagine, Prodotto.volantino) \
    .join(Prodotto, Carrello.codice_articolo == Prodotto.codice_articolo) \
    .filter(Carrello.user_id == current_user.id) \
    .all()
    return render_template('carrello.html', prodotti=prodotti)

@app.route('/')
def home():
    return render_template('home.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    form = LoginForm()
    if form.validate_on_submit():
        user = User.query.filter_by(username=form.username.data).first()
        if user:
            if bcrypt.check_password_hash(user.password, form.password.data):
                login_user(user)
                flash('Accesso riuscito!', 'success')
                return redirect(url_for('dashboard'))
            else:
                # Caso di password errata
                flash('Password non valida. Riprova.', 'danger')
        else:
            # Caso di username non esistente
            flash('Nome utente non trovato. Controlla i dati o registrati.', 'danger')
            
    return render_template('login.html', form=form)

@app.route('/logout', methods=['GET', 'POST'])
@login_required
def logout():
    logout_user()
    flash('Sei stato disconnesso.', 'info')
    return redirect(url_for('login'))

@app.route('/dashboard', methods=['GET', 'POST'])
@login_required
def dashboard():
    return render_template("dashboard.html")

@app.route('/register', methods=['GET', 'POST'])
def register():
    form = RegisterForm()
    
    if request.method == 'GET':
        flash('Inizia la registrazione. Ti invieremo un link via email per completare il processo.', 'info') 
        
    if form.validate_on_submit():
        existing_user = User.query.filter(
            or_(
                User.username == form.username.data,
                User.email == form.email.data,
                User.telefono == form.telefono.data
            )
        ).first()
        
        if existing_user:
            flash('Nome utente, email o numero di telefono già registrati.', 'danger')
            return redirect(url_for('register'))
            
        nuovo_utente_temp = User(
            username=form.username.data,
            password='temp',  
            email=form.email.data,
            telefono=form.telefono.data,
            iscritto=False
        )
        db.session.add(nuovo_utente_temp)
        db.session.commit()

        token = serializer.dumps(nuovo_utente_temp.email, salt='registration-salt')
        registration_url = url_for('complete_registration', token=token, _external=True)
        
        msg = Message('Completa la tua registrazione', recipients=[nuovo_utente_temp.email])
        msg.body = f"Ciao {nuovo_utente_temp.username},\n\nPer completare la tua registrazione, clicca sul seguente link: {registration_url}\n\nIl link scadrà tra un'ora."
        try:
            mail.send(msg)
            flash('Ti abbiamo inviato un\'email. Clicca sul link per completare la registrazione.', 'info')
        except Exception as e:
            flash(f'Errore nell\'invio dell\'email. Riprova più tardi.', 'danger')
            print(f"Errore nell'invio email di registrazione: {e}")
            db.session.delete(nuovo_utente_temp)
            db.session.commit() 
            
        return redirect(url_for('login'))
    
    return render_template('register.html', form=form)

@app.route('/admin/upload_anagrafica_csv', methods=['GET', 'POST'])
@login_required
def admin_upload_anagrafica_csv():
    if not current_user.is_admin:
        flash('Non hai i permessi per accedere a questa pagina.', 'danger')
        return redirect(url_for('dashboard'))

    form = CsvUploadForm()

    CSV_FIELD_MAPPING = {
        'Codice Articolo': 'codice_articolo',
        'Descrizione': 'descrizione',
        'Prezzo': 'prezzo',
        'Prezzo Unitario': 'prezzo_un',
        'Brand': 'brand',
        'Categoria': 'categoria',
        'Badge': 'badge',
        'Volantino': 'volantino',
        'Disponibilità': 'disponibilita',
        'URL Immagine': 'url_immagine',
        'Href Immagine': 'url_prodotto_fornitore'
    }

    if form.validate_on_submit():
        selected_fornitore_id = form.cod_fornitore.data
        if selected_fornitore_id == 0:
            flash('Seleziona un fornitore valido prima di caricare il file.', 'danger')
            return render_template('admin_upload_anagrafica_csv.html', title='Aggiorna Anagrafica CSV', form=form)

        file = form.csv_file.data
        
        updated_products = 0
        new_products = 0
        
        try:
            csv_file_stream = TextIOWrapper(file.stream, encoding='utf-8')
            csv_reader = csv.DictReader(csv_file_stream)
            
            existing_suppliers = {f.id: f for f in Fornitore.query.all()}
            existing_products_map = {p.codice_articolo: p for p in Prodotto.query.all()}
            
            changes_to_commit = []
            
            for row_num, row in enumerate(csv_reader, 2):
                codice_articolo_csv = row.get('Codice Articolo')
                if not codice_articolo_csv:
                    flash(f'Riga {row_num}: "Codice Articolo" mancante, riga saltata.', 'warning')
                    continue

                product = existing_products_map.get(codice_articolo_csv)
                
                if product:
                    has_changes = False
                    if product.cod_fornitore != selected_fornitore_id:
                        changes_to_commit.append(Variazioni(
                            utente_id=current_user.id,
                            tabella='prodotto',
                            campo='cod_fornitore',
                            vecchio_valore=str(product.cod_fornitore),
                            nuovo_valore=str(selected_fornitore_id),
                            id_prodotto=product.id
                        ))
                        product.cod_fornitore = selected_fornitore_id
                        has_changes = True

                    for csv_col, field_name in CSV_FIELD_MAPPING.items():
                        if field_name == 'codice_articolo':
                            continue

                        new_value_csv = row.get(csv_col)
                        old_value = getattr(product, field_name, None)
                        
                        if field_name == 'prezzo':
                            try:
                                new_value_parsed = float(new_value_csv.replace(',', '.')) if new_value_csv else None
                            except (ValueError, TypeError):
                                flash(f'Riga {row_num}, Prodotto {codice_articolo_csv}: Valore non numerico per il prezzo, campo ignorato.', 'warning')
                                continue
                            if old_value is not None and new_value_parsed is not None and not abs(float(old_value) - new_value_parsed) < 0.001:
                                changes_to_commit.append(Variazioni(
                                    utente_id=current_user.id,
                                    tabella='prodotto',
                                    campo=field_name,
                                    vecchio_valore=str(old_value),
                                    nuovo_valore=str(new_value_parsed),
                                    id_prodotto=product.id
                                ))
                                setattr(product, field_name, new_value_parsed)
                                has_changes = True
                        elif field_name == 'disponibilita':
                            try:
                                new_value_parsed = int(float(new_value_csv)) if new_value_csv else 0
                            except (ValueError, TypeError):
                                new_value_parsed = 0  # Default a 0 se non è convertibile
                            new_disponibilita = new_value_parsed
                            if str(old_value) != str(new_disponibilita):
                                changes_to_commit.append(Variazioni(
                                    utente_id=current_user.id,
                                    tabella='prodotto',
                                    campo=field_name,
                                    vecchio_valore=str(old_value),
                                    nuovo_valore=str(new_disponibilita),
                                    id_prodotto=product.id
                                ))
                                setattr(product, field_name, new_disponibilita)
                                has_changes = True
                        else:
                            if str(old_value if old_value is not None else '') != str(new_value_csv if new_value_csv is not None else ''):
                                changes_to_commit.append(Variazioni(
                                    utente_id=current_user.id,
                                    tabella='prodotto',
                                    campo=field_name,
                                    vecchio_valore=str(old_value),
                                    nuovo_valore=str(new_value_csv),
                                    id_prodotto=product.id
                                ))
                                setattr(product, field_name, new_value_csv)
                                has_changes = True

                    if has_changes:
                        db.session.add(product)
                        updated_products += 1

                else:
                    new_product_data = {}
                    valid_new_product = True
                    new_product_data['cod_fornitore'] = selected_fornitore_id

                    for csv_col, field_name in CSV_FIELD_MAPPING.items():
                        new_value_csv = row.get(csv_col)
                        
                        if field_name == 'prezzo':
                            try:
                                new_product_data[field_name] = float(new_value_csv.replace(',', '.')) if new_value_csv else 0.0
                            except (ValueError, TypeError):
                                flash(f'Riga {row_num}, Nuovo Prodotto {codice_articolo_csv}: Valore non numerico per il prezzo, impostato a 0.0.', 'warning')
                                new_product_data[field_name] = 0.0
                        elif field_name == 'disponibilita':
                            new_product_data[field_name] = (new_value_csv.lower() in ['sì', 'si', '1']) if new_value_csv else False
                        else:
                            new_product_data[field_name] = new_value_csv
                    
                    if valid_new_product and new_product_data.get('codice_articolo'):
                        if not new_product_data.get('url_immagine') or not new_product_data['url_immagine'].strip():
                            new_product_data['url_immagine'] = get_default_image_url()
                        elif not (new_product_data['url_immagine'].startswith('http://') or new_product_data['url_immagine'].startswith('https://') or new_product_data['url_immagine'].startswith('/static/')):
                                new_product_data['url_immagine'] = get_default_image_url()
                        
                        new_product = Prodotto(**new_product_data)
                        db.session.add(new_product)
                        db.session.flush()

                        changes_to_commit.append(Variazioni(
                            utente_id=current_user.id,
                            tabella='prodotto',
                            campo='creazione_prodotto',
                            vecchio_valore='N/A',
                            nuovo_valore=f'Prodotto creato con Codice: {new_product.codice_articolo}, ID: {new_product.id}',
                            id_prodotto=new_product.id
                        ))
                        new_products += 1
                    elif valid_new_product:
                        flash(f'Riga {row_num}: Nuovo prodotto senza "Codice Articolo" valido, riga saltata.', 'warning')
            
            for change in changes_to_commit:
                db.session.add(change)
            db.session.commit()
            
            total_variations = len(changes_to_commit)
            flash(f'Aggiornamento completato! Prodotti aggiornati: {updated_products}, Nuovi prodotti: {new_products}, Variazioni registrate: {total_variations}.', 'success')

        except Exception as e:
            db.session.rollback()
            flash(f'Si è verificato un errore critico durante l\'elaborazione del file: {e}', 'danger')
            app.logger.error(f"Errore upload CSV: {e}", exc_info=True)

        return redirect(url_for('admin_upload_anagrafica_csv'))

    return render_template('admin_upload_anagrafica_csv.html', title='Aggiorna Anagrafica CSV', form=form)

@app.route('/admin/products', methods=['GET', 'POST'])
@app.route('/admin/products/<int:product_id>', methods=['GET', 'POST'])
@login_required
def admin_products(product_id=None):
    if not current_user.is_admin:
        flash('Non hai i permessi per accedere a questa sezione.', 'danger')
        return redirect(url_for('home'))

    form = ProductForm()
    
    fornitori_choices = [(f.id, f.ragionesociale) for f in Fornitore.query.order_by(Fornitore.ragionesociale).all()]
    form.cod_fornitore.choices = [(0, 'Seleziona un fornitore')] + fornitori_choices

    product_to_edit = None
    if product_id:
        product_to_edit = Prodotto.query.get_or_404(product_id)
        if request.method == 'GET':
            form.id.data = product_to_edit.id
            form.codice_articolo.data = product_to_edit.codice_articolo
            form.descrizione.data = product_to_edit.descrizione
            form.prezzo.data = product_to_edit.prezzo
            form.prezzo_un.data = product_to_edit.prezzo_un
            form.cod_fornitore.data = product_to_edit.fornitore.id if product_to_edit.fornitore else 0
            form.brand.data = product_to_edit.brand
            form.categoria.data = product_to_edit.categoria
            form.badge.data = product_to_edit.badge
            form.volantino.data = product_to_edit.volantino
            form.disponibilita.data = product_to_edit.disponibilita
            form.url_prodotto_fornitore.data = product_to_edit.url_prodotto_fornitore
            form.url_immagine.data = product_to_edit.url_immagine
            # Rimosso il riferimento a form.submit.label.text qui
            
    if form.validate_on_submit():
        selected_fornitore = Fornitore.query.get(form.cod_fornitore.data)
        
        if not selected_fornitore or form.cod_fornitore.data == 0:
            flash('Selezionare un fornitore valido.', 'danger')
            products_with_variations = db.session.query(Prodotto).options(
                db.joinedload(Prodotto.variazioni_prodotto) 
            ).all()
            return render_template('admin_products.html', form=form, products=products_with_variations, is_edit_mode=(product_id is not None or form.id.data is not None))

        if product_id or form.id.data:
            id_to_edit = product_id if product_id else form.id.data
            product_to_edit = Prodotto.query.get(id_to_edit)
            
            if not product_to_edit:
                flash('Prodotto da modificare non trovato.', 'danger')
                return redirect(url_for('admin_products'))

            changes_recorded = False
            for field_name, form_data in {
                'codice_articolo': form.codice_articolo.data,
                'descrizione': form.descrizione.data,
                'prezzo': form.prezzo.data,
                'prezzo_un': form.prezzo_un.data,
                'cod_fornitore': selected_fornitore.id,
                'brand': form.brand.data,
                'categoria': form.categoria.data,
                'badge': form.badge.data,
                'volantino': form.volantino.data,
                'disponibilita': form.disponibilita.data,
                'url_prodotto_fornitore': form.url_prodotto_fornitore.data,
                'url_immagine': form.url_immagine.data
            }.items():
                old_value = getattr(product_to_edit, field_name)
                # Conversione esplicita a stringa per confronto e registrazione delle variazioni
                if str(old_value) != str(form_data):
                    db.session.add(Variazioni(
                        utente_id=current_user.id,
                        tabella='prodotto',
                        campo=field_name,
                        vecchio_valore=str(old_value),
                        nuovo_valore=str(form_data),
                        id_prodotto=product_to_edit.id
                    ))
                    setattr(product_to_edit, field_name, form_data)
                    changes_recorded = True

            # Gestione dell'upload e dell'eliminazione della vecchia immagine
            if form.url_immagine.data: # Se un file è stato effettivamente caricato tramite il form
                file = form.url_immagine.data
                if allowed_file(file.filename): # Controlla se l'estensione del file è consentita
                    filename = secure_filename(file.filename)
                    product_images_folder = os.path.join(app.root_path, 'static', 'img', 'products')
                    if not os.path.exists(product_images_folder):
                        os.makedirs(product_images_folder)
                    
                    # Verificare se l'URL dell'immagine esistente è un percorso locale e non l'immagine di default
                    # e solo allora tentare di eliminarlo
                    if product_to_edit.url_immagine and \
                        product_to_edit.url_immagine.startswith('/static/img/products/') and \
                        'default_product.png' not in product_to_edit.url_immagine:
                        
                        # Estrai solo il nome del file dall'URL per costruire il percorso locale
                        old_image_filename = os.path.basename(product_to_edit.url_immagine)
                        old_path = os.path.join(product_images_folder, old_image_filename)
                        
                        # Controlla se il file esiste prima di tentare di rimuoverlo
                        if os.path.exists(old_path):
                            try:
                                os.remove(old_path)
                                app.logger.info(f"Vecchia immagine eliminata: {old_path}")
                            except OSError as e:
                                # Logga l'errore ma non bloccare l'applicazione
                                app.logger.error(f"Errore durante l'eliminazione del vecchio file immagine {old_path}: {e}")
                                flash(f"Attenzione: Impossibile eliminare la vecchia immagine. Controllare i permessi del file. {e}", 'warning')
                        else:
                            app.logger.warning(f"File immagine da eliminare non trovato: {old_path}")

                    # Salva il nuovo file caricato
                    file.save(os.path.join(product_images_folder, filename))
                    new_image_url = url_for('static', filename=f'img/products/{filename}')
                    
                    db.session.add(Variazioni(
                        utente_id=current_user.id,
                        tabella='prodotto',
                        campo='url_immagine',
                        vecchio_valore=str(product_to_edit.url_immagine),
                        nuovo_valore=new_image_url,
                        id_prodotto=product_to_edit.id
                    ))
                    product_to_edit.url_immagine = new_image_url
                    changes_recorded = True
                else:
                    flash('Tipo di file immagine non consentito.', 'warning')
                    products_with_variations = db.session.query(Prodotto).options(
                        db.joinedload(Prodotto.variazioni_prodotto)
                    ).all()
                    return render_template('admin_products.html', form=form, products=products_with_variations, is_edit_mode=True)
            db.session.commit()
            flash('Prodotto aggiornato con successo!', 'success')
            return redirect(url_for('admin_products', product_id=product_to_edit.id))
        else:
            # Logica per l'aggiunta di un NUOVO prodotto
            new_product = Prodotto(
                codice_articolo=form.codice_articolo.data,
                descrizione=form.descrizione.data,
                prezzo=form.prezzo.data,
                prezzo_un=form.prezzo_un.data,
                cod_fornitore=selected_fornitore.id,
                brand=form.brand.data,
                categoria=form.categoria.data,
                badge=form.badge.data,
                volantino=form.volantino.data,
                disponibilita=form.disponibilita.data,
                url_prodotto_fornitore=form.url_prodotto_fornitore.data,
                url_immagine=get_default_image_url() # Default se non fornita
            )
            if form.url_immagine.data: 
                # Se un'immagine è stata caricata
                file = form.url_immagine.data
                if allowed_file(file.filename):
                    filename = secure_filename(file.filename)
                    product_images_folder = os.path.join(app.root_path, 'static', 'img', 'products')
                    if not os.path.exists(product_images_folder):
                        os.makedirs(product_images_folder)
                    file.save(os.path.join(product_images_folder, filename))
                    new_product.url_immagine = url_for('static', filename=f'img/products/{filename}')
                else:
                    flash('Tipo di file immagine non consentito per il nuovo prodotto.', 'warning')
                    products_with_variations = db.session.query(Prodotto).options(
                        db.joinedload(Prodotto.variazioni_prodotto)
                    ).all()
                    return render_template('admin_products.html', form=form, products=products_with_variations, is_edit_mode=False)
            db.session.add(new_product)
            db.session.flush()
            db.session.add(Variazioni(
                utente_id=current_user.id,
                tabella='prodotto',
                campo='creazione_prodotto',
                vecchio_valore='N/A',
                nuovo_valore=f'Prodotto creato con ID: {new_product.id}',
                id_prodotto=new_product.id
            ))
            db.session.commit()
            flash('Prodotto aggiunto con successo!', 'success')
            return redirect(url_for('admin_products'))
    # Recupera i prodotti e ORDINA le variazioni per data in ordine decrescente
    products_with_variations = db.session.query(Prodotto).options(
        db.joinedload(Prodotto.variazioni_prodotto)
    ).all()
    is_edit_mode = (product_id is not None) or (form.id.data is not None and form.id.data != '')
    return render_template('admin_products.html', form=form, products=products_with_variations, is_edit_mode=is_edit_mode)

@app.route('/api/product/<int:product_id>/variations', methods=['GET'])
@login_required
def api_product_variations(product_id):
    if not current_user.is_admin:
        return jsonify({"error": "Unauthorized"}), 403
    product = Prodotto.query.get(product_id)
    if not product:
        return jsonify({"error": "Product not found"}), 404
    try:
        variations = Variazioni.query.filter_by(id_prodotto=product_id).order_by(Variazioni.data.desc()).all()
        variations_data = []
        for v in variations:
            user_mod = User.query.get(v.utente_id)
            username = user_mod.username if user_mod else 'Sconosciuto'
            variations_data.append({
                'data': v.data.isoformat(),
                'utente_id': v.utente_id,
                'username': username,
                'tabella': v.tabella,
                'campo': v.campo,
                # Assicurati che questi valori siano sempre stringhe per la serializzazione JSON
                'vecchio_valore': str(v.vecchio_valore) if v.vecchio_valore is not None else '',
                'nuovo_valore': str(v.nuovo_valore) if v.nuovo_valore is not None else '',
                'id_prodotto': v.id_prodotto
            })
        return jsonify({'variations': variations_data})
    except Exception as e:
        # Logga l'errore per il debug lato server
        app.logger.error(f"Errore nel recupero o serializzazione delle variazioni per prodotto {product_id}: {e}", exc_info=True)
        # Restituisci un errore JSON al frontend
        return jsonify({"error": f"Errore interno del server durante il caricamento delle variazioni: {str(e)}"}), 500

@app.route('/admin/products/delete/<int:product_id>', methods=['POST'])
@login_required
def admin_delete_product(product_id):
    if not current_user.is_admin:
        flash('Non hai i permessi per eliminare i prodotti.', 'danger')
        return redirect(url_for('home'))
    product_to_delete = Prodotto.query.get_or_404(product_id)
    try:
        # Quando elimini un prodotto, assicurati di eliminare anche le sue variazioni associate
        Variazioni.query.filter_by(id_prodotto=product_to_delete.id).delete()
        db.session.delete(product_to_delete)
        db.session.commit()
        flash(f'Prodotto "{product_to_delete.descrizione}" eliminato con successo!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Errore durante l\'eliminazione del prodotto: {e}', 'danger')
    return redirect(url_for('admin_products'))

@app.route('/modifica_profilo', methods=['GET', 'POST'])
@login_required
def modifica_profilo():
    form = CompleteProfileForm()
    indirizzo_utente = None
    if current_user.indirizzi:
        indirizzo_utente = next((addr for addr in current_user.indirizzi if addr.is_principale), None)
    if not indirizzo_utente:
        indirizzo_utente = current_user.indirizzi[0] if current_user.indirizzi else None
    if form.validate_on_submit():
        try:
            current_user.nome_completo = form.nome_completo.data
            current_user.telefono = form.telefono.data
            current_user.email = form.email.data
            if not indirizzo_utente:
                nuovo_indirizzo = Indirizzo(
                    via=form.via.data,
                    civico=form.civico.data,
                    citta=form.citta.data,
                    provincia=form.provincia.data,
                    cap=form.cap.data,
                    utente=current_user,
                    is_principale=True
                )
                db.session.add(nuovo_indirizzo)
            else:
                indirizzo_utente.via = form.via.data
                indirizzo_utente.civico = form.civico.data
                indirizzo_utente.citta = form.citta.data
                indirizzo_utente.provincia = form.provincia.data
                indirizzo_utente.cap = form.cap.data
            current_user.negozio_id = form.negozio_id.data
            if 'immagine_profilo' in request.files and request.files['immagine_profilo'].filename != '':
                file = request.files['immagine_profilo']
                if file and allowed_file(file.filename):
                    if current_user.immagine_profilo and current_user.immagine_profilo != 'default_user.png':
                        # La variabile old_path deve essere definita qui per essere nel suo scope
                        old_path = os.path.join(app.config['UPLOAD_FOLDER'], current_user.immagine_profilo)
                        if os.path.exists(old_path):
                            os.remove(old_path)
                    filename = secure_filename(f"user_{current_user.id}_{file.filename}")
                    file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
                    current_user.immagine_profilo = filename
                else:
                    flash('Tipo di file non consentito per l\'immagine di profilo.', 'warning')
                    return render_template('modifica_profilo.html', form=form)
            db.session.commit()
            flash('Profilo aggiornato con successo!', 'success')
            return redirect(url_for('dashboard'))
        except Exception as e:
            db.session.rollback()
            print(f"Errore durante il salvataggio: {str(e)}")
            flash(f'Errore durante il salvataggio: {str(e)}', 'danger')
            return render_template('modifica_profilo.html', form=form)
    elif request.method == 'GET':
        form.nome_completo.data = current_user.nome_completo
        form.telefono.data = current_user.telefono
        form.email.data = current_user.email
        form.negozio_id.data = current_user.negozio_id
        if indirizzo_utente:
            form.via.data = indirizzo_utente.via
            form.civico.data = indirizzo_utente.civico
            form.citta.data = indirizzo_utente.citta
            form.provincia.data = indirizzo_utente.provincia
            form.cap.data = indirizzo_utente.cap
    return render_template('modifica_profilo.html', form=form)

@app.route('/admin/cart_items')
@login_required
def admin_cart_items():
    if not current_user.is_admin:
        flash('Accesso non autorizzato.', 'danger')
        return redirect(url_for('home'))
    return "Pagina di gestione carrelli (Admin)"

@app.route("/shop", methods=['GET']) 
@login_required
def shop():
    categorie = [c[0] for c in db.session.query(Prodotto.categoria).distinct().order_by(Prodotto.categoria).all()]
    
    search_query = request.args.get('query', '').strip()
    categoria_selezionata = request.args.get('categoria_selezionata')
    
    query = Prodotto.query.filter(Prodotto.url_prodotto_fornitore.notlike('%*'))
    
    if not categoria_selezionata and not search_query:
        query = query.filter(Prodotto.volantino.like('Si'))
    elif categoria_selezionata and categoria_selezionata != 'tutte':
        query = query.filter_by(categoria=categoria_selezionata)
    
    if search_query:
        query = query.filter(
            or_(
                Prodotto.descrizione.ilike(f'%{search_query}%'),
                Prodotto.codice_articolo.ilike(f'%{search_query}%'),
                Prodotto.brand.ilike(f'%{search_query}%')
            )
        )
    
    prodotti = query.all()
    
    today = datetime.now().date()

    for prodotto in prodotti:
        prodotto.disponibile = (prodotto.disponibilita is not None and prodotto.disponibilita >= 20)
        prodotto.testo_disponibilita = f"{prodotto.disponibilita} unità" if prodotto.disponibilita is not None else "Disponibile"
        
        if prodotto.fornitore and prodotto.fornitore.giorni_consegna:
            prodotto.data_ritiro = calculate_delivery_date(
                today,
                prodotto.fornitore.giorni_consegna,
                prodotto.fornitore.ordine_entro_giorni # NUOVO PARAMETRO
            )
        else:
            prodotto.data_ritiro = "Info non disponibile" 
    
    return render_template("shop.html", 
                         prodotti=prodotti, 
                         categorie=categorie,
                         categoria_selezionata=categoria_selezionata,
                         search_query=search_query,
                         mostra_solo_volantino=not (categoria_selezionata or search_query))
    
@app.route('/aggiungi_al_carrello/<string:idx>', methods=['POST'])
@login_required
def aggiungi_al_carrello(idx):
    if current_user.is_authenticated:
        user_id = current_user.id
        prodotto = Prodotto.query.filter(Prodotto.codice_articolo == idx).first()

        if prodotto:
            item = Carrello.query.filter_by(user_id=user_id, codice_articolo=prodotto.codice_articolo).first()

            try:
                # Ottieni la quantità richiesta dal form (se l'input esiste, altrimenti default a 1)
                requested_quantity = int(request.form.get('quantita', 1)) 
                if requested_quantity <= 0:
                    flash('La quantità da aggiungere deve essere un numero positivo.', 'warning')
                    return redirect(url_for('shop'))
            except (ValueError, TypeError):
                flash('Quantità non valida. Inserisci un numero intero.', 'danger')
                return redirect(url_for('shop'))

            if item:
                # Controlla il limite prima di incrementare l'articolo esistente
                new_total_quantity = item.quantita + requested_quantity
                if MAX_QUANTITY_IN_CART != -1 and new_total_quantity > MAX_QUANTITY_IN_CART:
                    flash(f'Non puoi aggiungere più di {MAX_QUANTITY_IN_CART} unità di questo prodotto al carrello. Hai già {item.quantita}.', 'danger')
                    return redirect(url_for('shop'))
                item.quantita = new_total_quantity # Aggiorna la quantità
            else:
                # Controlla il limite per un nuovo articolo
                if MAX_QUANTITY_IN_CART != -1 and requested_quantity > MAX_QUANTITY_IN_CART:
                    flash(f'Non puoi aggiungere più di {MAX_QUANTITY_IN_CART} unità di questo prodotto al carrello.', 'danger')
                    return redirect(url_for('shop'))
                nuovo_item = Carrello(
                    user_id=user_id,
                    codice_articolo=prodotto.codice_articolo,
                    quantita=requested_quantity,
                    prezzo=prodotto.prezzo
                )
                db.session.add(nuovo_item)

            db.session.commit()
            flash('Prodotto aggiunto al carrello!', 'success')
            return redirect(url_for('shop'))
        else:
            flash(f"Prodotto non trovato: {idx}", 'danger')
            return redirect(url_for('shop'))
    else:
        return redirect(url_for('login'))

@app.route("/filtra", methods=['POST'])
@login_required
def filtra():
 
    condizione = request.form.get('condizione')
    prodotti = Prodotto.query.filter(
        Prodotto.descrizione.like(f'%{condizione}%'),
        ~Prodotto.codice_articolo.like('%*%')
    ).all()
    return render_template("shop.html", 
                            risultato=prodotti, 
                            log_login=current_user.is_authenticated)
    
@app.route('/rimuovi_dal_carrello/<int:idx>', methods=['POST'])
@login_required
def rimuovi_dal_carrello(idx):
    if idx == 0:
        Carrello.query.filter_by(user_id=current_user.id).delete()
    else:
        prodotto = Carrello.query.filter_by(id=idx, user_id=current_user.id).first()
        if prodotto:
         
            db.session.delete(prodotto)
        else:
            flash('Prodotto nel carrello non trovato o non autorizzato.', 'danger')
            return redirect(url_for('mostra_carrello'))
    db.session.commit()
    flash('Prodotto/i rimosso/i dal carrello!', 'success')
    return redirect(url_for('mostra_carrello'))

@app.route('/modifica_quantita/<int:idx>', methods=['POST'])
@login_required
def modifica_quantita(idx):
    prodotto_carrello = Carrello.query.filter_by(id=idx, user_id=current_user.id).first()
    if not prodotto_carrello:
        flash('Prodotto nel carrello non trovato o non autorizzato.', 'danger')
        return redirect(url_for('mostra_carrello'))
    
    try:
        nuova_quantita = float(request.form.get('quantita'))
        # Assicurati che sia un intero, dato che le quantità di solito lo sono
        if not nuova_quantita.is_integer():
            flash('La quantità deve essere un numero intero.', 'warning')
            return redirect(url_for('mostra_carrello'))
        nuova_quantita = int(nuova_quantita)

        if nuova_quantita <= 0:
            flash('La quantità deve essere un numero positivo.', 'warning')
            return redirect(url_for('mostra_carrello'))
        
        # Applica il controllo sul limite massimo di quantità
        if MAX_QUANTITY_IN_CART != -1 and nuova_quantita > MAX_QUANTITY_IN_CART:
            flash(f'Non puoi avere più di {MAX_QUANTITY_IN_CART} unità di questo prodotto nel carrello.', 'danger')
            return redirect(url_for('mostra_carrello'))

        prodotto_carrello.quantita = nuova_quantita
        db.session.commit()
        flash('Quantità aggiornata!', 'success')
  
    except (ValueError, TypeError):
        flash('Quantità non valida. Inserisci un numero.', 'danger')
        db.session.rollback()
    except Exception as e:
        flash(f'Errore durante l\'aggiornamento della quantità: {e}', 'danger')
        db.session.rollback()
        
    return redirect(url_for('mostra_carrello'))

@app.route('/checkout', methods=['GET', 'POST']) # Permetti richieste POST
@login_required
def checkout():
    form_coupon = ApplyCouponForm() # Istanzia il nuovo form per il coupon

    totale_spesa = db.session.query(
        db.func.sum(Carrello.quantita * Carrello.prezzo)
    ).filter(Carrello.user_id == current_user.id).scalar() or Decimal('0.00')

    if totale_spesa == Decimal('0.00'):
        flash('Il tuo carrello è vuoto.', 'warning')
        return redirect(url_for('mostra_carrello'))

    if MAX_TOTAL_PRICE != -1 and totale_spesa > Decimal(str(MAX_TOTAL_PRICE)):
        flash(f'La spesa totale supera il limite massimo di {MAX_TOTAL_PRICE} €. Rimuovi alcuni articoli per procedere.', 'danger')
        return redirect(url_for('mostra_carrello'))

    contributo_spesa = Decimal('0.00')
    if CONTRIBUTO_SPESA != -1:
        contributo_spesa += Decimal(str(CONTRIBUTO_SPESA))

    quota_mensile = Decimal('0.00')
    if QUOTA_ASSOCIATIVA_MENSILE != -1:
        primo_giorno_del_mese = datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        ordini_questo_mese = Ordine_int.query.filter(
            Ordine_int.user_id == current_user.id,
            Ordine_int.data >= primo_giorno_del_mese
        ).count()

        if ordini_questo_mese == 0:
            quota_mensile = Decimal(str(QUOTA_ASSOCIATIVA_MENSILE))
            flash(f'È stata aggiunta una quota associativa mensile di {QUOTA_ASSOCIATIVA_MENSILE} €. Questo avviene solo sulla prima spesa del mese.', 'info')

    totale_finale = totale_spesa + contributo_spesa + quota_mensile

    applied_coupon = None
    coupon_discount = Decimal('0.00')

    # --- Gestione Coupon ---
    # Controlla se un coupon è già applicato nella sessione
    if 'applied_coupon_id' in session:
        applied_coupon = Coupon.query.get(session['applied_coupon_id'])
        # Verifica la validità del coupon nella sessione
        if applied_coupon and not applied_coupon.usato and applied_coupon.utente_id == current_user.id and \
           (applied_coupon.data_scadenza is None or applied_coupon.data_scadenza >= datetime.now().date()):
            coupon_discount = applied_coupon.importo
            totale_finale = max(Decimal('0.00'), totale_finale - coupon_discount) # Assicurati che il totale non scenda sotto zero
        else:
            # Coupon nella sessione non più valido o scaduto, rimuovilo
            session.pop('applied_coupon_id', None)
            applied_coupon = None
            flash('Il coupon applicato in precedenza non è più valido o è scaduto.', 'warning')


    if request.method == 'POST':
        # Logica per la rimozione del coupon
        if 'remove_coupon' in request.form:
            if 'applied_coupon_id' in session:
                session.pop('applied_coupon_id', None)
                flash('Coupon rimosso con successo!', 'info')
            else:
                flash('Nessun coupon applicato da rimuovere.', 'warning')
            return redirect(url_for('checkout'))

        # Logica per l'applicazione di un nuovo coupon
        if form_coupon.validate_on_submit():
            coupon_code_input = form_coupon.coupon_code.data

            # Cerca il coupon usando il codice esatto (case-sensitive)
            coupon = Coupon.query.filter_by(hash_coupon=coupon_code_input).first()

            if not coupon:
                flash('Codice coupon non valido.', 'danger')
            elif coupon.usato:
                flash('Questo coupon è già stato utilizzato.', 'danger')
            elif coupon.utente_id != current_user.id:
                flash('Questo coupon non è destinato a te.', 'danger')
            elif coupon.data_scadenza and coupon.data_scadenza < datetime.now().date():
                flash('Questo coupon è scaduto.', 'danger')
            elif 'applied_coupon_id' in session and session['applied_coupon_id'] == coupon.id:
                flash('Questo coupon è già applicato.', 'info')
            else:
                # Applica il coupon
                coupon_discount = coupon.importo
                totale_finale = max(Decimal('0.00'), totale_finale - coupon_discount)
                session['applied_coupon_id'] = coupon.id # Memorizza l'ID del coupon nella sessione
                applied_coupon = coupon # Aggiorna l'oggetto per il rendering nel template
                flash(f'Coupon "{coupon_code_input}" applicato con successo! Sconto di {coupon_discount:.2f} €.', 'success')
            return redirect(url_for('checkout')) # Reindirizza per aggiornare la pagina con il coupon applicato


    return render_template('checkout.html',
                           totale_spesa=totale_spesa,
                           totale_finale=totale_finale,
                           contributo_spesa=contributo_spesa,
                           quota_mensile=quota_mensile,
                           form_coupon=form_coupon,
                           applied_coupon=applied_coupon,
                           coupon_discount=coupon_discount)

@app.route('/mostra_ordini')
@login_required
def mostra_ordini():
    """
    Mostra la pagina con il riepilogo di tutti gli ordini dell'utente.
    """
    # Recupera tutte le intestazioni degli ordini per l'utente corrente, ordinate per data decrescente
    ordini_utente = Ordine_int.query.filter_by(user_id=current_user.id).order_by(Ordine_int.data.desc()).all()
    
    return render_template('mostra_ordini.html', ordini=ordini_utente)

@app.route('/mostra_dettagli_ordine/<int:order_id>')
@login_required
def mostra_dettagli_ordine(order_id):
    """
    Mostra i dettagli di un singolo ordine per l'utente corrente.
    """
    ordine = Ordine_int.query.filter_by(id=order_id, user_id=current_user.id).first_or_404()
    
    # Pre-carica i dettagli dell'ordine per evitare query N+1 nel template
    dettagli_ordine = Ordine_det.query.filter_by(id_intestazione=ordine.id).all()
    
    # Recupera i nomi dei prodotti per i dettagli
    for dettaglio in dettagli_ordine:
        prodotto = Prodotto.query.filter_by(id=dettaglio.prodotto_id).first()
        dettaglio.nome_prodotto = prodotto.descrizione if prodotto else "Prodotto Sconosciuto"

    return render_template('mostra_dettagli_ordine.html', ordine=ordine, dettagli_ordine=dettagli_ordine)

# Aggiungi questa rotta per la sessione di checkout Stripe
@app.route('/create-checkout-session', methods=['POST'])
@login_required
def create_checkout_session():
    stripe.api_key = os.environ.get('STRIPE_SECRET_KEY')
    
    print("Sono aall'interno di create-checout-session")
    totale_spesa = db.session.query(
        db.func.sum(Carrello.quantita * Carrello.prezzo)
    ).filter(Carrello.user_id == current_user.id).scalar() or Decimal('0.00')

    costo_aggiuntivo = Decimal('0.00')
    if CONTRIBUTO_SPESA != -1:
        costo_aggiuntivo += Decimal(str(CONTRIBUTO_SPESA))

    quota_mensile_applicata = Decimal('0.00')
    if QUOTA_ASSOCIATIVA_MENSILE != -1:
        primo_giorno_del_mese = datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        ordini_questo_mese = Ordine_int.query.filter(
            Ordine_int.user_id == current_user.id,
            Ordine_int.data >= primo_giorno_del_mese
        ).count()
        if ordini_questo_mese == 0:
            quota_mensile_applicata = Decimal(str(QUOTA_ASSOCIATIVA_MENSILE))

    totale_finale = totale_spesa + costo_aggiuntivo + quota_mensile_applicata

    totale_in_centesimi = int(totale_finale * 100)

    try:
        checkout_session = stripe.checkout.Session.create(
            line_items=[
                {
                    'price_data': {
                        'currency': 'eur',
                        'product_data': {
                            'name': 'Spesa Totale',
                        },
                        'unit_amount': totale_in_centesimi,
                    },
                    'quantity': 1,
                },
            ],
            mode='payment',
            success_url=url_for('finalizza_ordine_stripe', _external=True), # Cambiato qui
            cancel_url=url_for('checkout_cancel', _external=True),
        )
        return redirect(checkout_session.url, code=303)
    except Exception as e:
        flash(f'Si è verificato un errore con il pagamento: {e}', 'danger')
        return redirect(url_for('checkout'))

@app.route('/finalizza_ordine_stripe')
@login_required
def finalizza_ordine_stripe():
    carrello_utente = Carrello.query.filter_by(user_id=current_user.id).all()
    if not carrello_utente:
        flash('Il carrello è vuoto, non è possibile finalizzare l\'ordine.', 'danger')
        return redirect(url_for('mostra_carrello'))

    totale_lordo = sum(item.quantita * item.prezzo for item in carrello_utente)
    contributo_spesa_val = Decimal(str(CONTRIBUTO_SPESA)) if CONTRIBUTO_SPESA != -1 else Decimal('0.00')
    quota_mensile_val = Decimal('0.00')
    if QUOTA_ASSOCIATIVA_MENSILE != -1:
        primo_giorno_del_mese = datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        ordini_questo_mese = Ordine_int.query.filter(
            Ordine_int.user_id == current_user.id,
            Ordine_int.data >= primo_giorno_del_mese
        ).count()
        if ordini_questo_mese == 0:
            quota_mensile_val = Decimal(str(QUOTA_ASSOCIATIVA_MENSILE))
    
    totale_finale = totale_lordo + contributo_spesa_val + quota_mensile_val

    nuovo_ordine_int = Ordine_int(
        user_id=current_user.id,
        totale_lordo=totale_lordo,
        contributo_spesa=contributo_spesa_val,
        quota_associativa_mensile=quota_mensile_val,
        totale_finale=totale_finale,
        pagato=True, # Pagato con Stripe
        consegnato=False,
        payment_method='stripe' # Metodo di pagamento Stripe
    )
    db.session.add(nuovo_ordine_int)
    db.session.commit()

    for item in carrello_utente:
        prodotto = Prodotto.query.filter_by(codice_articolo=item.codice_articolo).first()
        if prodotto:
            nuovo_ordine_det = Ordine_det(
                id_intestazione=nuovo_ordine_int.id,
                prodotto_id=prodotto.id,
                codice_articolo=item.codice_articolo,
                quantita=item.quantita,
                prezzo_unitario=item.prezzo,
                ricevuto=False,
                consegnato=False
            )
            db.session.add(nuovo_ordine_det)
    
    Carrello.query.filter_by(user_id=current_user.id).delete()
    db.session.commit()
    
    if 'applied_coupon_id' in session:
        applied_coupon = Coupon.query.get(session['applied_coupon_id'])
        if applied_coupon:
            applied_coupon.usato = True
            db.session.add(applied_coupon) # Marca il coupon come usato nel DB
        session.pop('applied_coupon_id', None) # Rimuovi dalla sessione

    flash('Ordine completato con successo tramite Stripe!', 'success')
    return redirect(url_for('mostra_ordini'))

@app.route('/process_cash_order', methods=['POST'])
@login_required
def process_cash_order():
    carrello_utente = Carrello.query.filter_by(user_id=current_user.id).all()
    if not carrello_utente:
        flash('Il carrello è vuoto, non è possibile finalizzare l\'ordine.', 'danger')
        return redirect(url_for('mostra_carrello'))

    totale_lordo = sum(item.quantita * item.prezzo for item in carrello_utente)
    contributo_spesa_val = Decimal(str(CONTRIBUTO_SPESA)) if CONTRIBUTO_SPESA != -1 else Decimal('0.00')
    quota_mensile_val = Decimal('0.00')
    if QUOTA_ASSOCIATIVA_MENSILE != -1:
        primo_giorno_del_mese = datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        ordini_questo_mese = Ordine_int.query.filter(
            Ordine_int.user_id == current_user.id,
            Ordine_int.data >= primo_giorno_del_mese
        ).count()
        if ordini_questo_mese == 0:
            quota_mensile_val = Decimal(str(QUOTA_ASSOCIATIVA_MENSILE))
    
    totale_finale = totale_lordo + contributo_spesa_val + quota_mensile_val

    nuovo_ordine_int = Ordine_int(
        user_id=current_user.id,
        totale_lordo=totale_lordo,
        contributo_spesa=contributo_spesa_val,
        quota_associativa_mensile=quota_mensile_val,
        totale_finale=totale_finale,
        pagato=False, # Non ancora pagato, in attesa di incasso in filiale
        consegnato=False,
        payment_method='cash' # Metodo di pagamento in contanti
    )
    db.session.add(nuovo_ordine_int)
    db.session.commit() # Commit qui per ottenere l'ID dell'ordine

    for item in carrello_utente:
        prodotto = Prodotto.query.filter_by(codice_articolo=item.codice_articolo).first()
        if prodotto:
            nuovo_ordine_det = Ordine_det(
                id_intestazione=nuovo_ordine_int.id,
                prodotto_id=prodotto.id,
                codice_articolo=item.codice_articolo,
                quantita=item.quantita,
                prezzo_unitario=item.prezzo,
                ricevuto=False,
                consegnato=False
            )
            db.session.add(nuovo_ordine_det)
    
    Carrello.query.filter_by(user_id=current_user.id).delete()
    db.session.commit()
    
    if 'applied_coupon_id' in session:
        applied_coupon = Coupon.query.get(session['applied_coupon_id'])
        if applied_coupon:
            applied_coupon.usato = True
            db.session.add(applied_coupon) # Marca il coupon come usato nel DB
        session.pop('applied_coupon_id', None) # Rimuovi dalla sessione

    flash('Ordine registrato! Potrai ritirarlo e pagare in contanti presso la filiale.', 'info')
    return redirect(url_for('mostra_ordini'))

@app.route('/checkout_cancel')
def checkout_cancel():
    flash('Pagamento annullato. Puoi riprovare.', 'warning')
    return redirect(url_for('mostra_carrello'))

# Funzione per svuotare l'intero carrello
@app.route('/svuota_carrello', methods=['POST'])
@login_required
def svuota_carrello():
    if current_user.is_authenticated:
        # Trova e rimuovi tutti gli elementi del carrello dell'utente corrente
        Carrello.query.filter_by(user_id=current_user.id).delete()
        db.session.commit()
        flash('Il carrello è stato svuotato.', 'success')
    return redirect(url_for('mostra_carrello'))

# Aggiungi questa funzione nel tuo app.py
@app.context_processor
def inject_global_vars():
    return {
        'MAX_QUANTITY_IN_CART': MAX_QUANTITY_IN_CART,
        'MAX_TOTAL_PRICE': MAX_TOTAL_PRICE,
        'CONTRIBUTO_SPESA': CONTRIBUTO_SPESA, # Nuova riga
        'QUOTA_ASSOCIATIVA_MENSILE': QUOTA_ASSOCIATIVA_MENSILE,
        'SHOP_ENABLED': SHOP_ENABLED # Nuova riga
    }

@app.context_processor
def inject_cart_data():
    cart_data = {
        'numero_prodotti': 0,
        'totale_spesa': 0,
        'ruolo_utente': 'guest'
  
    }
    
    
    if current_user.is_authenticated:
        risultato = db.session.query(
            db.func.sum(Carrello.quantita).label('quantita_totale'),
            db.func.sum(Carrello.quantita * Carrello.prezzo).label('totale_spesa')
        ).filter(Carrello.user_id == current_user.id).first()
        
        cart_data['numero_prodotti'] = int(risultato.quantita_totale) if risultato.quantita_totale else 0
        cart_data['totale_spesa'] = risultato.totale_spesa if risultato.totale_spesa else 0
       
        cart_data['ruolo_utente'] = current_user.ruolo
    
    return {'carrello': cart_data}

@app.route('/admin/fornitori', methods=['GET', 'POST'])
@login_required
def admin_fornitori():
    if not current_user.is_admin:
        flash('Non hai i permessi per accedere a questa pagina.', 'danger')
        return redirect(url_for('dashboard'))

    form = FornitoreForm()
    
    if form.validate_on_submit():
        giorni_selezionati = ','.join(form.giorni_consegna.data)

        if form.id.data:
            # Modifica di un fornitore esistente
            fornitore = Fornitore.query.get_or_404(form.id.data)
            fornitore.ragionesociale = form.ragionesociale.data
            fornitore.indirizzo = form.indirizzo.data
            fornitore.cap = form.cap.data
            fornitore.piva = form.piva.data
            fornitore.telefono = form.telefono.data
            fornitore.giorni_consegna = giorni_selezionati 
            fornitore.ordine_entro_giorni = form.ordine_entro_giorni.data # SALVA NUOVO CAMPO
            db.session.commit()
            flash('Fornitore aggiornato con successo!', 'success')
        else:
            # Creazione di un nuovo fornitore
            nuovo_fornitore = Fornitore(
                ragionesociale=form.ragionesociale.data,
                indirizzo=form.indirizzo.data,
                cap=form.cap.data,
                piva=form.piva.data,
                telefono=form.telefono.data,
                giorni_consegna=giorni_selezionati,
                ordine_entro_giorni=form.ordine_entro_giorni.data # SALVA NUOVO CAMPO
            )
            db.session.add(nuovo_fornitore)
            db.session.commit()
            flash('Fornitore aggiunto con successo!', 'success')
        
        return redirect(url_for('admin_fornitori'))

    elif request.method == 'GET' and 'id' in request.args:
        fornitore_id = request.args.get('id')
        if fornitore_id:
            fornitore = Fornitore.query.get(fornitore_id)
            if fornitore:
                form.id.data = fornitore.id
                form.ragionesociale.data = fornitore.ragionesociale
                form.indirizzo.data = fornitore.indirizzo
                form.cap.data = fornitore.cap
                form.piva.data = fornitore.piva
                form.telefono.data = fornitore.telefono
                form.giorni_consegna.data = fornitore.giorni_consegna.split(',') if fornitore.giorni_consegna else []
                form.ordine_entro_giorni.data = fornitore.ordine_entro_giorni # POPOLA NUOVO CAMPO

    fornitori = Fornitore.query.order_by(Fornitore.ragionesociale).all()
    return render_template('admin_fornitori.html', title='Gestione Fornitori', fornitori=fornitori, form=form)

# Rotta dedicata per l'eliminazione
@app.route('/admin/fornitori/delete/<int:id>', methods=['POST'])
@login_required
def admin_fornitore_delete(id):
    if not current_user.is_admin:
        flash('Non hai i permessi per accedere a questa pagina.', 'danger')
        return redirect(url_for('dashboard'))
    
    fornitore = Fornitore.query.get_or_404(id)
    try:
        db.session.delete(fornitore)
        db.session.commit()
        flash('Fornitore eliminato con successo!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Errore: non è possibile eliminare il fornitore. Controlla che non ci siano prodotti associati.', 'danger')

    return redirect(url_for('admin_fornitori'))

@app.route('/forgot_password', methods=['GET', 'POST'])
def forgot_password():
    form = ForgotPasswordForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=form.email.data).first()
        if user:
            token = serializer.dumps(user.email, salt='password-reset-salt')
            reset_url = url_for('reset_password_token', token=token, _external=True)

            msg = Message('Reset della Password', recipients=[user.email])
            msg.body = f"Ciao {user.username},\n\nPer resettare la tua password, clicca sul seguente link: {reset_url}\n\nIl link scadrà tra un'ora. Se non sei stato tu, ignora questo messaggio."
            
            try:
                mail.send(msg)
                flash('Un link per il reset della password è stato inviato via email.', 'info')
                return redirect(url_for('login'))
            except Exception as e:
                flash(f'Errore nell\'invio dell\'email. Riprova più tardi.', 'danger')
                print(f"Errore nell'invio email di reset password: {e}")
                
        else:
            flash('Nessun account trovato con questa email.', 'danger')
            
    return render_template('forgot_password.html', form=form)

@app.route('/reset_password/<token>', methods=['GET', 'POST'])
def reset_password_token(token):
    try:
        email = serializer.loads(token, salt='password-reset-salt', max_age=3600)  # Token valido per 1 ora
    except:
        flash('Il link di reset è scaduto o non è valido.', 'danger')
        return redirect(url_for('forgot_password'))
    
    form = ResetPasswordForm()
    if form.validate_on_submit():
        user = User.query.filter_by(email=email).first()
        if user:
            hashed_password = bcrypt.generate_password_hash(form.password.data).decode('utf-8')
            user.password = hashed_password
            db.session.commit()
            flash('La tua password è stata resettata con successo! Ora puoi accedere.', 'success')
            return redirect(url_for('login'))
        else:
            flash('Si è verificato un errore. Riprova.', 'danger')
            return redirect(url_for('forgot_password'))
    
    return render_template('reset_password.html', form=form)

@app.route('/admin/ordini', methods=['GET'])
@login_required
def admin_ordini():
    """
    Pagina di amministrazione per visualizzare tutti gli ordini (lista a sinistra)
    e i dettagli/form di modifica di un ordine selezionato (a destra).
    Permette la lettura (Read) degli ordini.
    """
    if not current_user.is_admin:
        flash('Non hai i permessi per accedere a questa pagina.', 'danger')
        return redirect(url_for('dashboard'))

    # Recupera tutti gli ordini, ordinati per data decrescente
    ordini = Ordine_int.query.options(
        db.joinedload(Ordine_int.user) # Pre-carica l'utente per ogni ordine
    ).order_by(Ordine_int.data.desc()).all()
    
    ordine_selezionato = None
    form_modifica_ordine = AdminOrderForm() # Inizializza un form vuoto
    dettagli_ordine_selezionato = []

    # Controlla se un ordine specifico è stato richiesto per la modifica (GET parameter)
    order_id = request.args.get('order_id', type=int)
    if order_id:
        # Recupera l'ordine selezionato con i suoi dettagli e il prodotto associato
        ordine_selezionato = Ordine_int.query.options(
            db.joinedload(Ordine_int.user),
            db.joinedload(Ordine_int.dettagli).joinedload(Ordine_det.product)
        ).filter_by(id=order_id).first_or_404()

        # Popola il form con i dati dell'ordine selezionato
        form_modifica_ordine.id.data = ordine_selezionato.id
        form_modifica_ordine.user_id.data = ordine_selezionato.user_id
        form_modifica_ordine.data.data = ordine_selezionato.data.strftime('%d/%m/%Y %H:%M:%S')
        form_modifica_ordine.totale_lordo.data = f"{ordine_selezionato.totale_lordo:.2f} €"
        form_modifica_ordine.contributo_spesa.data = f"{ordine_selezionato.contributo_spesa:.2f} €"
        form_modifica_ordine.quota_associativa_mensile.data = f"{ordine_selezionato.quota_associativa_mensile:.2f} €"
        form_modifica_ordine.totale_finale.data = f"{ordine_selezionato.totale_finale:.2f} €"
        form_modifica_ordine.pagato.data = ordine_selezionato.pagato
        form_modifica_ordine.consegnato.data = ordine_selezionato.consegnato
        form_modifica_ordine.payment_method.data = ordine_selezionato.payment_method.capitalize()

        # Recupera i dettagli dell'ordine selezionato per visualizzarli nel template
        dettagli_ordine_selezionato = Ordine_det.query.filter_by(id_intestazione=ordine_selezionato.id).all()
        for dettaglio in dettagli_ordine_selezionato:
            prodotto = Prodotto.query.filter_by(id=dettaglio.prodotto_id).first()
            dettaglio.nome_prodotto = prodotto.descrizione if prodotto else "Prodotto Sconosciuto"

    return render_template('admin_ordini.html', 
                           ordini=ordini, # Lista di tutti gli ordini (pannello sx)
                           form=form_modifica_ordine, # Form per la modifica (pannello dx)
                           ordine_selezionato=ordine_selezionato, # L'oggetto ordine selezionato (per condizioni nel template)
                           dettagli_ordine_selezionato=dettagli_ordine_selezionato, # Dettagli dell'ordine selezionato
                           title='Gestione Ordini Admin')

@app.route('/admin/ordini/edit/<int:order_id>', methods=['POST']) 
@login_required
def admin_edit_order(order_id):
    """
    Gestisce la modifica (Update) di un ordine specifico tramite POST.
    Se l'ordine viene marcato come 'pagato' per la prima volta, genera e serve un PDF.
    """
    if not current_user.is_admin:
        flash('Non hai i permessi per accedere a questa pagina.', 'danger')
        return redirect(url_for('dashboard'))

    # Carica l'ordine con le relazioni necessarie per la generazione del PDF
    ordine = Ordine_int.query.options(
        db.joinedload(Ordine_int.user), 
        db.joinedload(Ordine_int.dettagli).joinedload(Ordine_det.product).joinedload(Prodotto.fornitore)
    ).get_or_404(order_id)
    
    form = AdminOrderForm()

    if form.validate_on_submit():
        old_pagato_status = ordine.pagato # Salva lo stato precedente di 'pagato'
        
        # Aggiorna i campi dell'ordine con i dati del form
        ordine.pagato = form.pagato.data
        ordine.consegnato = form.consegnato.data
        
        db.session.commit()
        flash(f'Ordine #{ordine.id} aggiornato con successo!', 'success')

        # Controlla se lo stato 'pagato' è cambiato da False a True
        if not old_pagato_status and ordine.pagato:
            payment_datetime_for_pdf = datetime.utcnow() # Usa l'ora attuale come timestamp di pagamento
            pdf_buffer = generate_payment_certificate_pdf(ordine, payment_datetime_for_pdf)
            
            # Restituisce il PDF direttamente per il download nel browser
            response = Response(pdf_buffer.getvalue(), mimetype='application/pdf')
            response.headers['Content-Disposition'] = f'attachment; filename=certificato_pagamento_ordine_{ordine.id}.pdf'
            return response
        
        # Se non c'è stato un cambio di stato a 'pagato' o la validazione fallisce, reindirizza normalmente
        return redirect(url_for('admin_ordini', order_id=ordine.id))
    else:
        # Se la validazione del form fallisce, reindirizza alla pagina degli ordini con gli errori
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"Errore nel campo '{field}': {error}", 'danger')
        return redirect(url_for('admin_ordini', order_id=ordine.id))


@app.route('/admin/ordini/delete/<int:order_id>', methods=['POST'])
@login_required
def admin_delete_order(order_id):
    """
    Pagina di amministrazione per eliminare un ordine specifico.
    Permette la cancellazione (Delete) di un ordine.
    """
    if not current_user.is_admin:
        flash('Non hai i permessi per accedere a questa pagina.', 'danger')
        return redirect(url_for('dashboard'))

    ordine = Ordine_int.query.get_or_404(order_id)
    
    try:
        # Grazie a cascade="all, delete-orphan" sui dettagli dell'ordine,
        # eliminando l'intestazione si eliminano anche i dettagli.
        db.session.delete(ordine)
        db.session.commit()
        flash(f'Ordine #{ordine.id} eliminato con successo!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Errore durante l\'eliminazione dell\'ordine #{ordine.id}: {e}', 'danger')
        app.logger.error(f"Errore eliminazione ordine {order_id}: {e}", exc_info=True)

    return redirect(url_for('admin_ordini'))

@app.route('/admin/coupons', methods=['GET'])
@login_required
def admin_coupons():
    """
    Pagina di amministrazione per visualizzare tutti i coupon (lista a sinistra)
    e i dettagli/form di creazione/modifica di un coupon (a destra).
    """
    if not current_user.is_admin:
        flash('Non hai i permessi per accedere a questa pagina.', 'danger')
        return redirect(url_for('dashboard'))

    all_coupons = Coupon.query.options(db.joinedload(Coupon.utente)).order_by(Coupon.data_emissione.desc()).all()
    
    coupon_selezionato = None
    form = AdminCouponForm()
    
    coupon_id = request.args.get('coupon_id', type=int)
    if coupon_id:
        coupon_selezionato = Coupon.query.options(db.joinedload(Coupon.utente)).get_or_404(coupon_id)
        
        # Popola il form con i dati del coupon selezionato
        form.id.data = coupon_selezionato.id
        form.hash_coupon.data = coupon_selezionato.hash_coupon
        form.utente_id.data = coupon_selezionato.utente_id
        form.importo.data = coupon_selezionato.importo
        
        # Data di emissione (solo lettura) può rimanere stringa formattata
        form.data_emissione.data = coupon_selezionato.data_emissione.strftime('%d/%m/%Y %H:%M:%S') if coupon_selezionato.data_emissione else ''
        
        # *** CORREZIONE QUI: Passa l'oggetto data, non una stringa formattata ***
        # Se data_scadenza è un datetime.datetime, prendi solo la parte della data (.date())
        form.data_scadenza.data = coupon_selezionato.data_scadenza.date() if coupon_selezionato.data_scadenza else None
        
        form.riferimento.data = coupon_selezionato.riferimento
        form.usato.data = coupon_selezionato.usato
        
        form.submit.label.text = 'Aggiorna Coupon' # Cambia il testo del pulsante

    return render_template('admin_coupons.html',
                           all_coupons=all_coupons,
                           form=form,
                           coupon_selezionato=coupon_selezionato,
                           title='Gestione Coupon Admin')
    

    """
    Pagina di amministrazione per visualizzare tutti i coupon (lista a sinistra)
    e i dettagli/form di creazione/modifica di un coupon (a destra).
    """
    if not current_user.is_admin:
        flash('Non hai i permessi per accedere a questa pagina.', 'danger')
        return redirect(url_for('dashboard'))

    all_coupons = Coupon.query.options(db.joinedload(Coupon.utente)).order_by(Coupon.data_emissione.desc()).all()
    
    coupon_selezionato = None
    form = AdminCouponForm()
    
    coupon_id = request.args.get('coupon_id', type=int)
    if coupon_id:
        coupon_selezionato = Coupon.query.options(db.joinedload(Coupon.utente)).get_or_404(coupon_id)
        
        # Popola il form con i dati del coupon selezionato
        form.id.data = coupon_selezionato.id
        form.hash_coupon.data = coupon_selezionato.hash_coupon
        form.utente_id.data = coupon_selezionato.utente_id
        form.importo.data = coupon_selezionato.importo
        form.data_emissione.data = coupon_selezionato.data_emissione.strftime('%d/%m/%Y %H:%M:%S') if coupon_selezionato.data_emissione else ''
        form.data_scadenza.data = coupon_selezionato.data_scadenza.strftime('%Y-%m-%d') if coupon_selezionato.data_scadenza else '' # Formato HTML5 date
        form.riferimento.data = coupon_selezionato.riferimento
        form.usato.data = coupon_selezionato.usato
        
        form.submit.label.text = 'Aggiorna Coupon' # Cambia il testo del pulsante

    return render_template('admin_coupons.html',
                           all_coupons=all_coupons,
                           form=form,
                           coupon_selezionato=coupon_selezionato,
                           title='Gestione Coupon Admin')

@app.route('/admin/coupons/create', methods=['POST'])
@login_required
def admin_create_coupon():
    """
    Gestisce la creazione (Create) di un nuovo coupon tramite POST.
    """
    if not current_user.is_admin:
        flash('Non hai i permessi per creare coupon.', 'danger')
        return redirect(url_for('dashboard'))

    form = AdminCouponForm()
    if form.validate_on_submit():
        nuovo_coupon = Coupon(
            hash_coupon=form.hash_coupon.data,
            utente_id=form.utente_id.data,
            importo=form.importo.data,
            data_emissione=datetime.utcnow(), # Imposta la data di emissione corrente
            data_scadenza=form.data_scadenza.data,
            riferimento=form.riferimento.data,
            usato=form.usato.data
        )
        db.session.add(nuovo_coupon)
        db.session.commit()
        flash(f'Coupon "{nuovo_coupon.hash_coupon}" creato con successo!', 'success')
        return redirect(url_for('admin_coupons', coupon_id=nuovo_coupon.id)) # Reindirizza mostrando il nuovo coupon
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"Errore nel campo '{field}': {error}", 'danger')
        # In caso di errore, reindirizza alla pagina principale per ripopolare il form
        return redirect(url_for('admin_coupons'))


@app.route('/admin/coupons/edit/<int:coupon_id>', methods=['POST'])
@login_required
def admin_edit_coupon(coupon_id):
    """
    Gestisce la modifica (Update) di un coupon specifico tramite POST.
    """
    if not current_user.is_admin:
        flash('Non hai i permessi per modificare coupon.', 'danger')
        return redirect(url_for('dashboard'))

    coupon = Coupon.query.get_or_404(coupon_id)
    form = AdminCouponForm() # Re-istanziato per la validazione POST
    
    if form.validate_on_submit():
        coupon.hash_coupon = form.hash_coupon.data
        coupon.utente_id = form.utente_id.data
        coupon.importo = form.importo.data
        coupon.data_scadenza = form.data_scadenza.data
        coupon.riferimento = form.riferimento.data
        coupon.usato = form.usato.data
        
        db.session.commit()
        flash(f'Coupon "{coupon.hash_coupon}" aggiornato con successo!', 'success')
        return redirect(url_for('admin_coupons', coupon_id=coupon.id)) # Reindirizza all'ordine modificato
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"Errore nel campo '{field}': {error}", 'danger')
        # In caso di errore, reindirizza alla pagina principale per ripopolare il form
        return redirect(url_for('admin_coupons', coupon_id=coupon.id))


@app.route('/admin/coupons/delete/<int:coupon_id>', methods=['POST'])
@login_required
def admin_delete_coupon(coupon_id):
    """
    Gestisce l'eliminazione (Delete) di un coupon specifico tramite POST.
    """
    if not current_user.is_admin:
        flash('Non hai i permessi per eliminare coupon.', 'danger')
        return redirect(url_for('dashboard'))

    coupon = Coupon.query.get_or_404(coupon_id)
    try:
        db.session.delete(coupon)
        db.session.commit()
        flash(f'Coupon "{coupon.hash_coupon}" eliminato con successo!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Errore durante l\'eliminazione del coupon "{coupon.hash_coupon}": {e}', 'danger')
        app.logger.error(f"Errore eliminazione coupon {coupon_id}: {e}", exc_info=True)

    return redirect(url_for('admin_coupons'))

@app.route('/admin/users', methods=['GET'])
@login_required
def admin_users():
    """
    Pagina di amministrazione per visualizzare tutti gli utenti (lista a sinistra)
    e il form per creare/modificare un utente (a destra).
    """
    if not current_user.is_admin:
        flash('Non hai i permessi per accedere a questa pagina.', 'danger')
        return redirect(url_for('dashboard'))

    all_users = User.query.options(db.joinedload(User.negozio)).order_by(User.username).all()
    
    user_selezionato = None
    form = AdminUserForm()
    
    user_id = request.args.get('user_id', type=int)
    if user_id:
        user_selezionato = User.query.options(db.joinedload(User.negozio)).get_or_404(user_id)
        
        # Popola il form con i dati dell'utente selezionato
        form.id.data = user_selezionato.id
        form.username.data = user_selezionato.username
        form.email.data = user_selezionato.email
        form.telefono.data = user_selezionato.telefono
        # La password non viene popolata per sicurezza
        form.ruolo.data = user_selezionato.ruolo
        form.negozio_id.data = user_selezionato.negozio_id if user_selezionato.negozio_id else 0
        form.iscritto.data = user_selezionato.iscritto
        # L'immagine profilo non viene popolata direttamente nel FileField

        form.submit.label.text = 'Aggiorna Utente' # Cambia il testo del pulsante

    return render_template('admin_users.html',
                           all_users=all_users,
                           form=form,
                           user_selezionato=user_selezionato,
                           title='Gestione Utenti Admin')


@app.route('/admin/users/create', methods=['POST'])
@login_required
def admin_create_user():
    """
    Gestisce la creazione di un nuovo utente da parte dell'amministratore,
    saltando la verifica in due fasi e permettendo email non uniche se 'iscritto' è true.
    """
    if not current_user.is_admin:
        flash('Non hai i permessi per creare utenti.', 'danger')
        return redirect(url_for('dashboard'))

    form = AdminUserForm()
    # Il campo password è reso obbligatorio solo per la creazione
    form.password.validators = [DataRequired(), Length(min=8)]
    
    if form.validate_on_submit():
        # Costruisci le condizioni di unicità dinamicamente
        uniqueness_checks = [
            User.username == form.username.data,
            User.telefono == form.telefono.data
        ]

        # Aggiungi il controllo di unicità per l'email SOLO SE l'utente NON è marcato come 'iscritto'
        # o se l'email non è vuota e vogliamo comunque l'unicità per un'email fornita.
        # Per la "vecchietta", se l'admin spunta 'iscritto', l'email può non essere unica.
        if not form.iscritto.data and form.email.data: # Se non è un'iscrizione manuale admin e l'email è fornita
            uniqueness_checks.append(User.email == form.email.data)
        # Se 'iscritto' è True o l'email è vuota, non aggiungiamo l'email al controllo di unicità

        existing_user = User.query.filter(or_(*uniqueness_checks)).first()
        
        if existing_user:
            # Messaggi di errore specifici
            if existing_user.username == form.username.data:
                flash('Username già registrato. Per piacere scegline uno diverso!', 'danger')
            elif (not form.iscritto.data and form.email.data and existing_user.email == form.email.data):
                flash('Email già registrata. Per piacere scegline una diversa!', 'danger')
            elif existing_user.telefono == form.telefono.data:
                flash('Numero di telefono già registrato. Per piacere scegline uno diverso!', 'danger')
            return redirect(url_for('admin_users'))

        hashed_password = bcrypt.generate_password_hash(form.password.data).decode('utf-8')
        
        new_user = User(
            username=form.username.data,
            email=form.email.data,
            telefono=form.telefono.data,
            password=hashed_password,
            ruolo=form.ruolo.data,
            negozio_id=form.negozio_id.data if form.negozio_id.data != 0 else None,
            iscritto=form.iscritto.data # Impostato dall'admin
        )
        
        # Gestione upload immagine profilo
        if form.immagine_profilo.data:
            file = form.immagine_profilo.data
            if file and allowed_file(file.filename):
                filename = secure_filename(f"user_{new_user.username}_{file.filename}") # Nome file più specifico
                file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
                new_user.immagine_profilo = filename
            else:
                flash('Tipo di file non consentito per l\'immagine di profilo. Utente creato senza immagine.', 'warning')
        
        db.session.add(new_user)
        db.session.commit()
        flash(f'Utente "{new_user.username}" creato con successo!', 'success')
        return redirect(url_for('admin_users', user_id=new_user.id))
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"Errore nel campo '{field}': {error}", 'danger')
        return redirect(url_for('admin_users'))


@app.route('/admin/users/edit/<int:user_id>', methods=['POST'])
@login_required
def admin_edit_user(user_id):
    """
    Gestisce la modifica di un utente esistente da parte dell'amministratore.
    Permette email non uniche se 'iscritto' è true.
    """
    if not current_user.is_admin:
        flash('Non hai i permessi per modificare utenti.', 'danger')
        return redirect(url_for('dashboard'))

    user_to_edit = User.query.get_or_404(user_id)
    form = AdminUserForm()
    
    # Rendi la password non obbligatoria per la modifica se non viene inserita
    form.password.validators = [Optional(), Length(min=8)]

    if form.validate_on_submit():
        # Costruisci le condizioni di unicità dinamicamente, escludendo l'utente corrente
        uniqueness_checks = [
            User.username == form.username.data,
            User.telefono == form.telefono.data
        ]

        # Aggiungi il controllo di unicità per l'email SOLO SE l'utente NON è marcato come 'iscritto'
        if not form.iscritto.data and form.email.data:
            uniqueness_checks.append(User.email == form.email.data)

        # Applica tutte le condizioni di unicità e assicurati di escludere l'utente che stiamo modificando
        existing_user = User.query.filter(
            and_(
                or_(*uniqueness_checks), # Le condizioni di unicità
                User.id != user_to_edit.id # Esclude l'utente che stiamo modificando
            )
        ).first()
        
        if existing_user:
            # Messaggi di errore specifici
            if existing_user.username == form.username.data:
                flash('Username già registrato da un altro utente. Per piacere scegline uno diverso!', 'danger')
            elif (not form.iscritto.data and form.email.data and existing_user.email == form.email.data):
                flash('Email già registrata da un altro utente. Per piacere scegline una diversa!', 'danger')
            elif existing_user.telefono == form.telefono.data:
                flash('Numero di telefono già registrato da un altro utente. Per piacere scegline uno diverso!', 'danger')
            return redirect(url_for('admin_users', user_id=user_to_edit.id))

        user_to_edit.username = form.username.data
        user_to_edit.email = form.email.data
        user_to_edit.telefono = form.telefono.data
        user_to_edit.ruolo = form.ruolo.data
        user_to_edit.negozio_id = form.negozio_id.data if form.negozio_id.data != 0 else None
        user_to_edit.iscritto = form.iscritto.data # Aggiorna lo stato di iscrizione

        # Aggiorna la password solo se il campo non è vuoto
        if form.password.data:
            user_to_edit.password = bcrypt.generate_password_hash(form.password.data).decode('utf-8')
        
        # Gestione upload/modifica immagine profilo
        if form.immagine_profilo.data: # Se è stato caricato un nuovo file
            file = form.immagine_profilo.data
            if file and allowed_file(file.filename):
                # Elimina la vecchia immagine se non è quella di default
                if user_to_edit.immagine_profilo and user_to_edit.immagine_profilo != 'default_user.png':
                    old_path = os.path.join(app.config['UPLOAD_FOLDER'], user_to_edit.immagine_profilo)
                    if os.path.exists(old_path):
                        os.remove(old_path)
                
                filename = secure_filename(f"user_{user_to_edit.username}_{file.filename}")
                file.save(os.path.join(app.config['UPLOAD_FOLDER'], filename))
                user_to_edit.immagine_profilo = filename
            else:
                flash('Tipo di file non consentito per l\'immagine di profilo. Immagine non aggiornata.', 'warning')
        
        db.session.commit()
        flash(f'Utente "{user_to_edit.username}" aggiornato con successo!', 'success')
        return redirect(url_for('admin_users', user_id=user_to_edit.id))
    else:
        for field, errors in form.errors.items():
            for error in errors:
                flash(f"Errore nel campo '{field}': {error}", 'danger')
        return redirect(url_for('admin_users', user_id=user_to_edit.id))

@app.route('/admin/users/delete/<int:user_id>', methods=['POST'])
@login_required
def admin_delete_user(user_id):
    """
    Gestisce l'eliminazione di un utente specifico da parte dell'amministratore.
    """
    if not current_user.is_admin:
        flash('Non hai i permessi per eliminare utenti.', 'danger')
        return redirect(url_for('dashboard'))

    user_to_delete = User.query.get_or_404(user_id)
    
    # Non permettere all'admin di eliminare se stesso
    if user_to_delete.id == current_user.id:
        flash('Non puoi eliminare il tuo stesso account amministratore!', 'danger')
        return redirect(url_for('admin_users'))

    try:
        # Se l'utente ha un'immagine profilo personalizzata, eliminala dal file system
        if user_to_delete.immagine_profilo and user_to_delete.immagine_profilo != 'default_user.png':
            file_path = os.path.join(app.config['UPLOAD_FOLDER'], user_to_delete.immagine_profilo)
            if os.path.exists(file_path):
                os.remove(file_path)

        db.session.delete(user_to_delete)
        db.session.commit()
        flash(f'Utente "{user_to_delete.username}" eliminato con successo!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Errore durante l\'eliminazione dell\'utente "{user_to_delete.username}": {e}', 'danger')
        app.logger.error(f"Errore eliminazione utente {user_id}: {e}", exc_info=True)

    return redirect(url_for('admin_users'))

@app.route('/api/update_product_availability/<int:product_id>', methods=['POST'])
@login_required
def update_product_availability(product_id):
    """
    Endpoint API per aggiornare la disponibilità di un prodotto specifico
    facendo scraping dall'URL specificato nel campo 'url_prodotto_fornitore' del prodotto.
    Il valore di disponibilità è contenuto nell'attributo 'max' di un elemento DOM.
    """
    if not current_user.is_admin: # Solo gli amministratori possono scatenare l'aggiornamento dello stock
        return jsonify({'success': False, 'message': 'Non autorizzato'}), 403

    product = Prodotto.query.get(product_id)
    if not product:
        return jsonify({'success': False, 'message': 'Prodotto non trovato'}), 404

    # Controlla se il fornitore è quello configurato per lo scraping (ID 1)
    if product.cod_fornitore != SCRAPING_CONFIG_FORNITORE_1['fornitore_id']:
        return jsonify({'success': False, 'message': f'Questo prodotto non è del fornitore #{SCRAPING_CONFIG_FORNITORE_1["fornitore_id"]} e non supporta lo scraping automatico tramite questa configurazione.'}), 400

    # L'URL di scraping è il campo url_prodotto_fornitore dell'articolo
    scraping_url = product.url_prodotto_fornitore
    if not scraping_url:
        return jsonify({'success': False, 'message': 'L\'URL di scraping non è specificato per questo prodotto (campo url_prodotto_fornitore vuoto).'}), 400

    config = SCRAPING_CONFIG_FORNITORE_1
    
    try:
        # Esegue la richiesta HTTP per ottenere la pagina del magazzino
        response = requests.get(scraping_url, timeout=10) # Timeout per evitare attese infinite
        response.raise_for_status() # Lancia un'eccezione per errori HTTP (es. 404, 500)

        # Analizza l'HTML con BeautifulSoup
        soup = BeautifulSoup(response.text, 'html.parser')
        
        new_disponibilita = None

        # Ricerca il valore nell'attributo 'max'
        if config['selector'] == 'max': 
            # Cerca tutti gli elementi che hanno un attributo 'max'
            elements_with_max = soup.find_all(attrs={'max': True})
            for element in elements_with_max:
                try:
                    # Tenta di convertire il valore dell'attributo 'max' in intero
                    value = int(element['max'])
                    new_disponibilita = value
                    break # Prende il primo valore valido trovato
                except ValueError:
                    continue # Ignora se il valore non è un intero
            
            if new_disponibilita is None:
                app.logger.warning(f"Attributo 'max' con valore intero non trovato in nessun elemento nell'URL {scraping_url}.")
                return jsonify({'success': False, 'message': 'Disponibilità (attributo "max") non trovata o formato non valido nella pagina di scraping.'}), 500
        else:
            # Questa parte è un fallback o per altri tipi di selettori che non sono 'max'.
            # Per ora, la tua richiesta specifica 'max', quindi questo blocco è meno rilevante ma può rimanere.
            max_element = soup.select_one(config['selector'])
            if max_element:
                new_disponibilita_str = max_element.get_text(strip=True)
                try:
                    new_disponibilita = int(new_disponibilita_str)
                except ValueError:
                    app.logger.error(f"Impossibile convertire '{new_disponibilita_str}' in intero per prodotto {product.codice_articolo} dal selettore CSS.")
                    return jsonify({'success': False, 'message': f'Impossibile leggere la disponibilità: formato non valido.'}), 500
            else:
                app.logger.warning(f"Elemento con selettore '{config['selector']}' non trovato nell'URL {scraping_url}.")
                return jsonify({'success': False, 'message': 'Disponibilità non trovata nella pagina di scraping.'}), 500

        # Aggiorna la disponibilità nel database
        product.disponibilita = new_disponibilita
        db.session.commit()
        app.logger.info(f"Disponibilità prodotto {product.codice_articolo} aggiornata a {new_disponibilita}.")
        return jsonify({'success': True, 'new_disponibilita': new_disponibilita, 'message': 'Disponibilità aggiornata con successo.'})

    except requests.exceptions.RequestException as e:
        app.logger.error(f"Errore di rete durante lo scraping per prodotto {product.codice_articolo} da {scraping_url}: {e}")
        return jsonify({'success': False, 'message': f'Errore di connessione al magazzino esterno: {e}'}), 500
    except Exception as e:
        app.logger.error(f"Errore inaspettato durante l'aggiornamento disponibilità per prodotto {product_id} da {scraping_url}: {e}", exc_info=True)
        return jsonify({'success': False, 'message': f'Errore interno del server durante l\'aggiornamento.'}), 500

if __name__ == '__main__':
    with app.app_context():
        db.create_all()
    app.run(debug=True)