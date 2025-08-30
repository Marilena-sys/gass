# database_ecommerce.py
from sqlalchemy import create_engine, Column, Integer, String, Float, ForeignKey, DateTime, Boolean, Enum
from sqlalchemy.orm import declarative_base, relationship, sessionmaker
from datetime import datetime
from enum import Enum as PyEnum

# Configurazione del database SQLite (puoi cambiare in PostgreSQL/MySQL se necessario)
#engine = create_engine('sqlite:///datacommerce.db')
engine = create_engine("mysql+mysqlconnector://root:@localhost/datacommerce", echo=True)
Base = declarative_base()
Session = sessionmaker(bind=engine)
session = Session()

# =============================================
#                 TABELLE
# =============================================

class Utente(Base):
    """Registra clienti e amministratori."""
    __tablename__ = 'utenti'
    
    id = Column(Integer, primary_key=True)
    email = Column(String(100), unique=True, nullable=False, comment="Email per accesso e notifiche")
    password_hash = Column(String(200), nullable=False, comment="Password crittografata")
    nome_completo = Column(String(100), comment="Nome e cognome")
    telefono = Column(String(20), comment="Numero di telefono")
    is_admin = Column(Boolean, default=False, comment="Se True, è un amministratore")
    data_creazione = Column(DateTime, default=datetime.now)
    
    # Relazioni
    ordini = relationship("Ordine", back_populates="utente")
    indirizzi = relationship("Indirizzo", back_populates="utente")
    
    

class Indirizzo(Base):
    """Indirizzi di spedizione/fatturazione degli utenti."""
    __tablename__ = 'indirizzi'
    
    id = Column(Integer, primary_key=True)
    utente_id = Column(Integer, ForeignKey('utenti.id'), nullable=False)
    via = Column(String(200), nullable=False, comment="Via e numero civico")
    citta = Column(String(50), nullable=False)
    provincia = Column(String(50), nullable=False)
    cap = Column(String(10), nullable=False)
    paese = Column(String(50), default="Italia")
    is_principale = Column(Boolean, default=False, comment="Indirizzo principale del cliente")
    
    # Relazioni
    utente = relationship("Utente", back_populates="indirizzi")

class Categoria(Base):
    """Classificazione dei prodotti (es. Elettronica, Abbigliamento)."""
    __tablename__ = 'categorie'
    
    id = Column(Integer, primary_key=True)
    nome = Column(String(50), nullable=False, comment="Nome categoria (es. 'Elettronica')")
    descrizione = Column(String(200), comment="Descrizione opzionale")
    
    # Relazioni
    prodotti = relationship("Prodotto", back_populates="categoria")

class Prodotto(Base):
    """Catalogo prodotti con dettagli di magazzino."""
    __tablename__ = 'prodotti'
    
    id = Column(Integer, primary_key=True)
    nome = Column(String(100), nullable=False, comment="Nome prodotto (es. 'iPhone 15')")
    descrizione = Column(String(500), comment="Descrizione dettagliata")
    prezzo = Column(Float, nullable=False, comment="Prezzo di vendita (IVA esclusa)")
    costo = Column(Float, comment="Costo di acquisto (per calcolo margini)")
    sku = Column(String(50), unique=True, comment="Codice univoco identificativo")
    quantita_magazzino = Column(Integer, default=0, comment="Quantità disponibile")
    categoria_id = Column(Integer, ForeignKey('categorie.id'), comment="Categoria di appartenenza")
    
    # Relazioni
    categoria = relationship("Categoria", back_populates="prodotti")
    movimenti_magazzino = relationship("MovimentoMagazzino", back_populates="prodotto")
    voci_ordine = relationship("VoceOrdine", back_populates="prodotto")

class Ordine(Base):
    """Ordini effettuati dai clienti."""
    __tablename__ = 'ordini'
    
    id = Column(Integer, primary_key=True)
    utente_id = Column(Integer, ForeignKey('utenti.id'), nullable=False)
    data_ordine = Column(DateTime, default=datetime.now, comment="Data e ora dell'ordine")
    stato = Column(String(20), default="in_attesa", comment="Stati: 'in_attesa', 'spedito', 'consegnato', 'annullato'")
    totale = Column(Float, nullable=False, comment="Totale ordine (IVA inclusa)")
    indirizzo_spedizione_id = Column(Integer, ForeignKey('indirizzi.id'), comment="Indirizzo di spedizione")
    
    # Relazioni
    utente = relationship("Utente", back_populates="ordini")
    voci_ordine = relationship("VoceOrdine", back_populates="ordine")
    pagamenti = relationship("Pagamento", back_populates="ordine")
    indirizzo_spedizione = relationship("Indirizzo")

class VoceOrdine(Base):
    """Dettaglio dei prodotti in ogni ordine."""
    __tablename__ = 'voci_ordine'
    
    id = Column(Integer, primary_key=True)
    ordine_id = Column(Integer, ForeignKey('ordini.id'), nullable=False)
    prodotto_id = Column(Integer, ForeignKey('prodotti.id'), nullable=False)
    quantita = Column(Integer, nullable=False, comment="Quantità acquistata")
    prezzo_unitario = Column(Float, nullable=False, comment="Prezzo al momento dell'ordine")
    
    # Relazioni
    ordine = relationship("Ordine", back_populates="voci_ordine")
    prodotto = relationship("Prodotto", back_populates="voci_ordine")

class MovimentoMagazzino(Base):
    """Registra entrate/uscite di magazzino."""
    __tablename__ = 'movimenti_magazzino'
    
    id = Column(Integer, primary_key=True)
    prodotto_id = Column(Integer, ForeignKey('prodotti.id'), nullable=False)
    quantita = Column(Integer, nullable=False, comment="Quantità positiva (entrata) o negativa (uscita)")
    tipo = Column(String(20), nullable=False, comment="Tipi: 'acquisto', 'vendita', 'resoconto', 'aggiustamento'")
    data_movimento = Column(DateTime, default=datetime.now)
    note = Column(String(200), comment="Motivo del movimento (es. 'Ordine #123')")
    
    # Relazioni
    prodotto = relationship("Prodotto", back_populates="movimenti_magazzino")

class Pagamento(Base):
    """Transazioni finanziarie (pagamenti, rimborsi, spese)."""
    __tablename__ = 'pagamenti'
    
    id = Column(Integer, primary_key=True)
    ordine_id = Column(Integer, ForeignKey('ordini.id'), comment="Collegamento all'ordine (se applicabile)")
    importo = Column(Float, nullable=False, comment="Importo positivo (entrata) o negativo (uscita)")
    metodo = Column(String(20), nullable=False, comment="Metodo: 'carta', 'paypal', 'bonifico', 'contanti'")
    stato = Column(String(20), default="completato", comment="Stati: 'completato', 'fallito', 'in_attesa'")
    data_transazione = Column(DateTime, default=datetime.now)
    
    # Relazioni
    ordine = relationship("Ordine", back_populates="pagamenti")

# =============================================
#               CREAZIONE DATABASE
# =============================================

def crea_database():
    """Crea tutte le tabelle nel database."""
    Base.metadata.create_all(engine)
    print("✅ Database creato con successo! File: 'ecommerce.db'")

if __name__ == "__main__":
    crea_database()