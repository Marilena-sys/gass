import csv
import re

def clean_price(price_str):
    """Pulisce e formatta il prezzo per WhatsApp"""
    try:
        price = float(price_str.replace(',', '.'))
        return f"{price:.2f}"
    except (ValueError, AttributeError):
        return "0.00"

def convert_to_whatsapp(input_file, output_file):
    # Campi richiesti da WhatsApp Business
    whatsapp_fields = [
        'id',                # Codice univoco prodotto (obbligatorio)
        'name',             # Nome prodotto (max 100 caratteri, obbligatorio)
        'description',      # Descrizione (opzionale)
        'price',            # Prezzo (formato numerico, obbligatorio)
        'currency',         # Valuta (obbligatorio)
        'url',              # Link al prodotto (opzionale)
        'image_url',        # URL immagine (obbligatorio)
        'retailer_id',      # Codice EAN/sku (opzionale)
        'brand',            # Marca (opzionale)
        'category'          # Categoria (opzionale)
    ]
    
    with open(input_file, 'r', encoding='utf-8') as infile, \
         open(output_file, 'w', newline='', encoding='utf-8') as outfile:
        
        reader = csv.DictReader(infile, delimiter=',')
        writer = csv.DictWriter(outfile, fieldnames=whatsapp_fields)
        
        writer.writeheader()
        
        for row in reader:
            # Costruisco la descrizione combinando i campi disponibili
            description = f"{row['Descrizione']} | Prezzo unitario: {row['Prezzo Unitario']}"
            
            # Creo la riga nel formato WhatsApp
            whatsapp_row = {
                'id': row['Codice Articolo'].strip(),
                'name': row['Descrizione'].strip()[:100],  # WhatsApp limita a 100 caratteri
                'description': description[:1024],           # Limite WhatsApp: 1024 caratteri
                'price': clean_price(row['Prezzo']),
                'currency': 'EUR',                          # Valuta fissa Euro
                'url': row['Href Immagine'].strip(),
                'image_url': row['URL Immagine'].strip(),
                'retailer_id': row['Codice Articolo'].strip(),  # Usiamo il codice articolo come ID
                'brand': row['Brand'].strip(),
                'category': row['Categoria'].strip() if row['Categoria'].strip() != 'N/A' else ''
            }
            
            writer.writerow(whatsapp_row)

    print(f"Conversione completata! File salvato come {output_file}")

# Esempio di utilizzo
input_csv = 'prodotti.csv'
output_csv = 'prodotti_whatsapp.csv'

convert_to_whatsapp(input_csv, output_csv)