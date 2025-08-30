import time
import csv
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.common.by import By
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager

# Imposta il numero massimo di prodotti da estrarre (-1 per tutti)
MAX_PRODOTTI = -1
# Lista dei brand da escludere (aggiungi qui i brand da filtrare)
BRAND_DA_ESCLUDERE = {"migro"}  # Scrivere sempre in minuscolo

# Configurazione WebDriver
chrome_options = Options()
chrome_options.add_argument("--headless")
chrome_options.add_argument("--disable-gpu")
chrome_options.add_argument("--window-size=1920x1080")

# Avvia WebDriver
service = Service(ChromeDriverManager().install())
driver = webdriver.Chrome(service=service, options=chrome_options)

# File CSV di output
csv_filename = "prodotti.csv"

# Memoria per tenere traccia dei codici già visti
codici_visti = {}

# Scrive l'intestazione del CSV
with open(csv_filename, "w", newline="", encoding="utf-8") as file:
    writer = csv.writer(file)
    writer.writerow([
        "Codice Articolo", "Descrizione", "Prezzo", "Prezzo Unitario", "Brand", 
        "Categoria", "Badge", "Volantino", "Disponibilità", "URL Immagine",
        "Href Immagine"
    ])

# URL base della pagina dei prodotti
base_url = "https://www.emporioamato.it/catalogo.html?keyricerca=&keyarticolo2="

def estrai_dati_pagina_prodotto(url):
    """Estrae categoria e disponibilità dalla pagina del prodotto"""
    try:
        # Apre una nuova scheda per non perdere il contesto principale
        original_window = driver.current_window_handle
        driver.switch_to.new_window('tab')
        driver.get(url)
        time.sleep(1.5)
        
        # Estrae la categoria
        try:
            categoria_elem = driver.find_element(By.CSS_SELECTOR, ".posted_in a")
            categoria = categoria_elem.text.strip()
        except:
            categoria = "N/A"

        # Estrae la disponibilità dal campo max
        try:
            qty_input = driver.find_element(By.CSS_SELECTOR, "input.qty[type='number']")
            disponibile = qty_input.get_attribute("max") or "0"
        except:
            disponibile = "0"
        
        # Chiude la scheda e torna alla finestra originale
        driver.close()
        driver.switch_to.window(original_window)
        return categoria, disponibile
    except Exception as e:
        print(f"⚠️ Errore durante l'estrazione dalla pagina prodotto: {e}")
        if len(driver.window_handles) > 1:
            driver.close()
            driver.switch_to.window(original_window)
        return "N/A", "0"

# Controllo pagine vuote
pagina = 1
pagine_senza_prodotti = 0
prodotti_estratti = 0

while True:
    if MAX_PRODOTTI != -1 and prodotti_estratti >= MAX_PRODOTTI:
        print("✅ Raggiunto il numero massimo di prodotti. Estrazione terminata.")
        break

    print(f"🔍 Analizzando pagina {pagina}...")
    driver.get(f"{base_url}&page={pagina}")
    time.sleep(3)

    prodotti = driver.find_elements(By.CLASS_NAME, "entry")

    if not prodotti:
        pagine_senza_prodotti += 1
        print(f"⚠️ Pagina {pagina} vuota ({pagine_senza_prodotti}/3)")
        if MAX_PRODOTTI == -1 and pagine_senza_prodotti >= 3:
            print("✅ Nessun altro prodotto trovato. Estrazione completata.")
            break
        pagina += 1
        continue
    else:
        pagine_senza_prodotti = 0  

    dati_prodotti = []

    for prodotto in prodotti:
        if MAX_PRODOTTI != -1 and prodotti_estratti >= MAX_PRODOTTI:
            break

        try:
            # Trova tutti i link dentro il prodotto
            links = prodotto.find_elements(By.TAG_NAME, "a")
            url_prodotto = None

            # Cerca il link che contiene "/articoli/"
            for link in links:
                href = link.get_attribute("href")
                if href and "/articoli/" in href:
                    url_prodotto = href
                    break

            if not url_prodotto:
                print("⚠️ Nessun URL prodotto trovato, salto...")
                continue

            print(f"🔗 URL prodotto trovato: {url_prodotto}")

            # Estrarre codice e descrizione
            parts = url_prodotto.split("/")
            if len(parts) >= 6:  
                codice_articolo = parts[-2]  
                descrizione = parts[-1].replace("-", " ").replace(".html", "").strip()
            else:
                codice_articolo = "N/A"
                descrizione = "N/A"

            print(f"✅ Codice Articolo: {codice_articolo}, Descrizione: {descrizione}")

            # Prezzo
            try:
                prezzo_elem = prodotto.find_element(By.CLASS_NAME, "woocommerce-Price-amount")
                prezzo = prezzo_elem.text.strip().replace(",", ".")  
            except:
                prezzo = "N/A"

            # Prezzo unitario
            try:
                prezzo_unitario_elem = prodotto.find_element(By.CSS_SELECTOR, ".inner.bag-style span[style*='font-size']")
                prezzo_unitario = prezzo_unitario_elem.text.strip().replace(",", ".")
            except:
                prezzo_unitario = "N/A"

            # Immagine prodotto e href del contenitore
            try:
                img_elem = prodotto.find_element(By.CLASS_NAME, "woo-entry-image-main")
                img_url = img_elem.get_attribute("src")
                href_immagine = img_elem.find_element(By.XPATH, "./ancestor::a").get_attribute("href")
            except:
                img_url = "N/A"
                href_immagine = "N/A"

            # Brand
            try:
                brand_elem = prodotto.find_element(By.CLASS_NAME, "pw_brand_product_list")
                brand = brand_elem.text.strip()
            except:
                brand = "N/A"

            # FILTRO: Escludi i prodotti con un brand non desiderato
            if brand.lower() in BRAND_DA_ESCLUDERE:
                print(f"🚫 Escluso prodotto '{codice_articolo}' perché ha il brand '{brand}'")
                continue

            # Estrae categoria e disponibilità dalla pagina del prodotto
            categoria, disponibile = estrai_dati_pagina_prodotto(href_immagine)

            # Badge promozionale
            try:
                badge_elem = prodotto.find_element(By.CLASS_NAME, "prd-badge2")
                badge_text = badge_elem.text.strip()
                volantino = "Sì" if "VOLANTINO" in badge_text.upper() else "No"
            except:
                badge_text = "N/A"
                volantino = "No"

            # Controllo duplicati e aggiunta dell'asterisco se necessario
            if codice_articolo in codici_visti:
                codice_articolo += "*"
            codici_visti[codice_articolo] = True

            # Salva il prodotto nella lista
            dati_prodotti.append([
                codice_articolo, descrizione, prezzo, prezzo_unitario, brand, 
                categoria, badge_text, volantino, disponibile, img_url,
                href_immagine
            ])
            prodotti_estratti += 1

        except Exception as e:
            print(f"⚠️ Errore durante l'estrazione di un prodotto: {e}")

    # Scrive i dati nel file CSV
    with open(csv_filename, "a", newline="", encoding="utf-8") as file:
        writer = csv.writer(file)
        writer.writerows(dati_prodotti)

    print(f"✅ {len(dati_prodotti)} prodotti salvati dalla pagina {pagina}.")
    
    pagina += 1

print(f"📁 Estrazione completata! {prodotti_estratti} prodotti salvati in '{csv_filename}'.")

# Chiude il browser
driver.quit()