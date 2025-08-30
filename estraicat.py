import time
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from webdriver_manager.chrome import ChromeDriverManager
from bs4 import BeautifulSoup
import json

def scrape_categories():
    # Configurazione per esecuzione in background
    chrome_options = Options()
    chrome_options.add_argument("--headless")  # Nessuna finestra browser
    chrome_options.add_argument("--disable-gpu")
    chrome_options.add_argument("--window-size=1920x1080")
    chrome_options.add_argument("--disable-notifications")
    chrome_options.add_argument("--disable-infobars")
    
    # Risolvi automaticamente il driver
    service = Service(ChromeDriverManager().install())
    driver = webdriver.Chrome(service=service, options=chrome_options)
    
    try:
        # 1. Accesso alla pagina
        driver.get("https://www.emporioamato.it/")
        time.sleep(3)  # Attesa iniziale
        
        # 2. Chiudi il banner cookie (se presente)
        try:
            driver.execute_script("""document.querySelector('div.cli-bar-container button.cli-btn')?.click()""")
            time.sleep(1)
        except:
            pass
        
        # 3. Apri il menu categorie
        try:
            driver.execute_script("""document.querySelector('a.menu-link[href*="categorie"]').click()""")
            time.sleep(2)  # Attesa per il menu
        except Exception as e:
            print("Errore click categorie:", e)
            return []
        
        # 4. Estrazione dati
        soup = BeautifulSoup(driver.page_source, 'html.parser')
        categories = []
        
        # Estrai tutti i livelli
        level1_items = soup.find_all(class_=lambda x: x and x.startswith('ma5-li-') and len(x.split('-')) == 3)
        
        for l1 in level1_items:
            try:
                l1_class = l1['class'][0]  # es: 'ma5-li-1'
                l1_idx = l1_class.split('-')[-1]  # es: '1'
                
                l1_data = extract_category_data(l1)
                l1_data['subcategories'] = []
                
                # Cerca sottocategorie di secondo livello
                level2_items = soup.find_all(class_=f'ma5-li-{l1_idx}-2')
                
                for l2 in level2_items:
                    try:
                        l2_class = l2['class'][0]  # es: 'ma5-li-1-2'
                        l2_idx = l2_class.split('-')[-1]  # es: '2'
                        
                        l2_data = extract_category_data(l2)
                        l2_data['subcategories'] = []
                        
                        # Cerca sottocategorie di terzo livello
                        level3_items = soup.find_all(class_=f'ma5-li-{l1_idx}-{l2_idx}-2')
                        
                        for l3 in level3_items:
                            try:
                                l3_data = extract_category_data(l3)
                                l2_data['subcategories'].append(l3_data)
                            except Exception as e:
                                print(f"Errore terzo livello: {e}")
                                continue
                        
                        l1_data['subcategories'].append(l2_data)
                    except Exception as e:
                        print(f"Errore secondo livello: {e}")
                        continue
                
                categories.append(l1_data)
            except Exception as e:
                print(f"Errore primo livello: {e}")
                continue
        
        return categories
    
    finally:
        driver.quit()

def extract_category_data(element):
    """Estrae nome, immagine e URL da un elemento categoria"""
    link = element.find('a')
    return {
        'name': link.find('b').get_text(strip=True) if link.find('b') else link.get_text(strip=True),
        'image': link.find('img')['src'] if link.find('img') else None,
        'url': link['href']
    }

if __name__ == "__main__":
    print("Avvio scraping in background...")
    start_time = time.time()
    
    result = scrape_categories()
    
    # Salva i risultati
    with open('categorie_emporio_amato.json', 'w', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    
    print(f"Operazione completata in {time.time() - start_time:.2f} secondi")
    print(f"Trovate {len(result)} categorie principali")
    print("Dati salvati in 'categorie_emporio_amato.json'")