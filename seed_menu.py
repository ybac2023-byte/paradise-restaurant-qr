import os
import sqlite3
from main import DB_PATH, init_db

init_db()

FULL_PARADISE_MENU = [
    # 1. Entrées Froides (6)
    ("Entrées Froides", "Salade César", "Laitue croquante, poulet grillé, copeaux de parmesan, croûtons dorés et sauce César maison", "700 DA"),
    ("Entrées Froides", "Salade Variée", "Assortiment de crudités fraîches de saison, œuf, olives et vinaigrette citronnée", "700 DA"),
    ("Entrées Froides", "Camembert Farcie aux Fruits Secs", "Camembert fondant garni de noix, amandes torréfiées, figues et filet de miel", "1100 DA"),
    ("Entrées Froides", "Salade du Vieux Port", "Crevettes, calamars marinés, agrumes et jeunes pousses fraîches", "1200 DA"),
    ("Entrées Froides", "Fraîcheur Paradise", "Avocat, mangue fraîche, crevettes royales et vinaigrette exotique", "1200 DA"),
    ("Entrées Froides", "Carpaccio de Crevette", "Fines tranches de crevettes marinées à l'huile d'olive, citron vert et fleur de sel", "1400 DA"),

    # 2. Entrées Chaudes (12)
    ("Entrées Chaudes", "Hrira", "Soupe traditionnelle parfumée aux herbes fraîches et épices douces", "400 DA"),
    ("Entrées Chaudes", "Soupe de Poissons", "Velouté riche de poissons méditerranéens, rouille et croûtons dorés", "600 DA"),
    ("Entrées Chaudes", "Bourek (2 pcs)", "Feuilles croustillantes dorées farcies à la viande hachée et persil plat", "450 DA"),
    ("Entrées Chaudes", "Bestilla au Poulet", "Feuilleté croustillant au poulet effiloché, amandes grillées et cannelle", "900 DA"),
    ("Entrées Chaudes", "Briouattes aux Crevettes", "Triangles croustillants farcis aux crevettes sautées et vermicelles parfumés", "950 DA"),
    ("Entrées Chaudes", "Khlii (Khli3)", "Préparation traditionnelle de viande confite parfumée aux épices", "800 DA"),
    ("Entrées Chaudes", "Gratin de Poulet", "Émincé de poulet à la crème légère gratiné au fromage fondant", "900 DA"),
    ("Entrées Chaudes", "Gratin de Crevettes", "Crevettes sautées nappées d'une sauce crémeuse gratinée au four", "1200 DA"),
    ("Entrées Chaudes", "Camembert BBQ Rôti", "Camembert entier rôti au romarin, servi chaud avec pain grillé", "1100 DA"),
    ("Entrées Chaudes", "Crevettes Scampi Sauce Tartare", "Crevettes dorées croustillantes accompagnées de sauce tartare maison", "1400 DA"),
    ("Entrées Chaudes", "Burger Paradise (V-H 200g)", "Pain brioché, steak haché 200g, cheddar affiné, oignons caramélisés et sauce maison", "1100 DA"),
    ("Entrées Chaudes", "Poulpe à la Galicienne", "Tentacules de poulpe tendres, huile d'olive vierge, paprika fumé et pommes fondantes", "1600 DA"),

    # 3. Menu Pizza (13)
    ("Menu Pizza", "Pizza Margherita", "Sauce tomate San Marzano, mozzarella fior di latte et basilic frais", "700 DA"),
    ("Menu Pizza", "Pizza Champignons", "Sauce tomate, mozzarella, champignons frais sautés et origan", "850 DA"),
    ("Menu Pizza", "Pizza Végétarienne", "Sauce tomate, mozzarella et assortiment de légumes grillés de saison", "900 DA"),
    ("Menu Pizza", "Pizza Campione", "Sauce tomate, mozzarella, viande hachée assaisonnée, champignons et œuf", "1000 DA"),
    ("Menu Pizza", "Pizza Royale", "Base crème ou tomate, mozzarella, blanc de poulet, champignons et olives", "1100 DA"),
    ("Menu Pizza", "Pizza 4 Fromages", "Mozzarella, gorgonzola, emmental et copeaux de parmesan affiné", "1100 DA"),
    ("Menu Pizza", "Pizza Napolitana", "Sauce tomate, mozzarella, filets d'anchois, câpres et olives noires", "1000 DA"),
    ("Menu Pizza", "Pizza Crevettes", "Sauce tomate, mozzarella, crevettes sautées à l'ail et persillade", "1300 DA"),
    ("Menu Pizza", "Pizza Pêcheur", "Sauce tomate, mozzarella, thon, crevettes et notes citronnées", "1350 DA"),
    ("Menu Pizza", "Pizza Fruits de Mer", "Sauce tomate, mozzarella, crevettes, calamars, moules et persillade", "1400 DA"),
    ("Menu Pizza", "Pizza Paradise", "Crème légère, mozzarella, saumon fumé, roquette fraîche et zestes de citron", "1600 DA"),
    ("Menu Pizza", "Pizza Burrata", "Sauce tomate, burrata crémeuse entière, tomates cerises et pesto de basilic", "1500 DA"),
    ("Menu Pizza", "Pizza Grand Bleu", "Création marine généreuse aux fruits de mer, saumon et mozzarella", "1700 DA"),

    # 4. Pasta & Couscous (10)
    ("Pasta & Couscous", "Chicken Pesto", "Tagliatelles au pesto de basilic frais, aiguillettes de poulet et parmesan", "1100 DA"),
    ("Pasta & Couscous", "Quatre Fromages (Gratiné au four)", "Penne nappées d'une sauce aux quatre fromages gratinées au four", "1100 DA"),
    ("Pasta & Couscous", "Fruits de Mer", "Linguine sautées aux crevettes, calamars, ail et huile d'olive vierge", "1450 DA"),
    ("Pasta & Couscous", "Saumon Fumé", "Tagliatelles à la crème légère, lanières de saumon fumé et aneth", "1500 DA"),
    ("Pasta & Couscous", "Nouilles aux Crevettes", "Nouilles sautées au wok avec crevettes fraîches et légumes croquants", "1400 DA"),
    ("Pasta & Couscous", "Macaronis aux Fruits de Mer", "Macaronis cuisinés dans une sauce marine parfumée aux fruits de mer", "1400 DA"),
    ("Pasta & Couscous", "Couscous Poulet aux Légumes", "Semoule fine roulée à la main, poulet fermier et sept légumes fondants", "1200 DA"),
    ("Pasta & Couscous", "Couscous Viande d'Agneau", "Semoule fine, épaule d'agneau fondante, pois chiches et légumes", "1600 DA"),
    ("Pasta & Couscous", "Seffa à la Tlemcénienne", "Couscous sucré-salé traditionnel aux amandes dorées, raisins secs et cannelle", "1300 DA"),
    ("Pasta & Couscous", "Lait Fermenté (Lben)", "Verre de lait fermenté frais traditionnel accompagnant le couscous", "200 DA"),

    # 5. Menu Viandes (18)
    ("Menu Viandes", "Brochette de Poulet (BBQ)", "Blanc de poulet mariné aux herbes grillé au feu de bois", "1200 DA"),
    ("Menu Viandes", "Poulet Biryani à l'Indienne", "Émincé de poulet mijoté aux épices douces, riz basmati parfumé", "1400 DA"),
    ("Menu Viandes", "Cordon Bleu", "Escalope de volaille dorée farcie au fromage fondant et jambon de dinde", "1350 DA"),
    ("Menu Viandes", "Ballotine de Volaille", "Suprême de volaille roulé farci aux champignons et fines herbes", "1450 DA"),
    ("Menu Viandes", "Suprême de Poulet Gratiné", "Blanc de poulet grillé nappé d'une sauce crémeuse gratinée", "1500 DA"),
    ("Menu Viandes", "Brochette Mixte (BBQ)", "Assortiment de brochettes de viandes marinées grillées à la braise", "1600 DA"),
    ("Menu Viandes", "Steak Haché (BBQ) Gratiné", "Steak haché grillé au feu de bois, sauce forestière et fromage gratiné", "1400 DA"),
    ("Menu Viandes", "Côtelette d'Agneau (BBQ)", "Côtelettes d'agneau tendres grillées à la braise, garniture au choix", "1900 DA"),
    ("Menu Viandes", "Roulade de Veau", "Roulade de veau fondante accompagnée de sa sauce réduite", "1900 DA"),
    ("Menu Viandes", "Entrecôte de Veau (BBQ)", "Belle pièce d'entrecôte de veau grillée, beurre maître d'hôtel", "2200 DA"),
    ("Menu Viandes", "Filet de Veau (BBQ)", "Cœur de filet de veau ultra-tendre grillé à votre convenance", "2500 DA"),
    ("Menu Viandes", "Tadjine Mhamer", "Viande d'agneau mijotée aux épices douces, amandes grillées et œufs", "1800 DA"),
    ("Menu Viandes", "Foie de Veau", "Tranches de foie de veau saisies à la minute, persillade et citron", "1800 DA"),
    ("Menu Viandes", "Rôti d'Agneau Farci", "Épaule d'agneau rôtie lentement farcie aux fruits secs et herbes", "2200 DA"),
    ("Menu Viandes", "Grillades Paradise (BBQ)", "Assortiment royal de viandes grillées au feu de bois pour amateurs de braise", "2600 DA"),
    ("Menu Viandes", "Côte de Veau", "Côte de veau épaisse grillée, jus corsé et accompagnement maison", "2400 DA"),
    ("Menu Viandes", "Supplément Sauce Viande", "Sauce poivre vert, forestière aux champignons ou roquefort", "250 DA"),
    ("Menu Viandes", "Spécialités Turques (Sur Commande)", "Assortiment gastronomique de grillades et mezzés turcs", "2800 DA"),

    # 6. Menu Poissons (16)
    ("Menu Poissons", "Crevettes Grillées ou Sautées à l'Ail", "Crevettes fraîches saisies à l'ail, persil plat et citron", "1800 DA"),
    ("Menu Poissons", "Crevettes Décortiquées en Sauce", "Crevettes décortiquées mijotées dans une sauce onctueuse parfumée", "1900 DA"),
    ("Menu Poissons", "Crevettes à la Sauce Dugléré", "Crevettes nappées d'une sauce fine aux tomates concassées et fines herbes", "1900 DA"),
    ("Menu Poissons", "Calamars Frits ou Sautés à l'Ail", "Anneaux de calamars tendres dorés ou sautés en persillade", "1700 DA"),
    ("Menu Poissons", "Calamars Farcis", "Calamars entiers farcis aux fruits de mer et herbes, sauce tomate légère", "1900 DA"),
    ("Menu Poissons", "Dorade Grillée (BBQ) ou au Four", "Dorade royale entière grillée, filet d'huile d'olive et citron", "1900 DA"),
    ("Menu Poissons", "Mélange de Poissons", "Friture ou grillade variée de poissons frais de la côte", "2200 DA"),
    ("Menu Poissons", "Merlan Frit, au Four ou Pané", "Filets de merlan frais préparés selon votre préférence", "1600 DA"),
    ("Menu Poissons", "Lotte Caramélisée", "Médaillons de lotte rôtis et légèrement caramélisés au jus d'agrumes", "2300 DA"),
    ("Menu Poissons", "Roulade de Poisson en Croûte", "Filet de poisson noble enveloppé d'une pâte feuilletée dorée", "2200 DA"),
    ("Menu Poissons", "Espadon Grillé (BBQ)", "Pavé d'espadon grillé à la flamme, sauce vierge aux agrumes", "2200 DA"),
    ("Menu Poissons", "Crevettes Royales", "Grosses crevettes royales grillées à la plancha et beurre citronné", "2600 DA"),
    ("Menu Poissons", "Saumon Frais", "Pavé de saumon rôti sur peau, émulsion citronnée et légumes", "2500 DA"),
    ("Menu Poissons", "Mélange Royal", "Plateau prestige de crustacés, crevettes royales, calamars et poissons", "3200 DA"),
    ("Menu Poissons", "Supplément Sauce Poisson", "Sauce beurre citronné, tartare ou ail et fines herbes", "250 DA"),
    ("Menu Poissons", "Paëlla Royale (Sur Commande)", "Riz safrané aux fruits de mer, crevettes royales, calamars et moules", "2800 DA"),

    # 7. Menu Enfant (2)
    ("Menu Enfant", "Cheese Burger (V-H 100g)", "Mini burger gourmand 100g, cheddar fondant et frites maison", "750 DA"),
    ("Menu Enfant", "Nuggets", "Aiguillettes de poulet panées croustillantes et frites dorées", "700 DA"),

    # 8. Desserts & Glaces (8)
    ("Desserts & Glaces", "Tiramisu", "Biscuit imbibé au café espresso, crème mascarpone onctueuse et cacao", "550 DA"),
    ("Desserts & Glaces", "Cheesecake", "Base biscuitée croustillante, crème fraîche vanillée et coulis", "600 DA"),
    ("Desserts & Glaces", "Mousse au Citron", "Mousse aérienne acidulée au citron frais et zestes confits", "500 DA"),
    ("Desserts & Glaces", "Mousse au Chocolat", "Mousse intense au chocolat noir et éclats de cacao", "500 DA"),
    ("Desserts & Glaces", "Crème Brûlée", "Crème onctueuse à la vanille Bourbon sous une fine croûte caramélisée", "550 DA"),
    ("Desserts & Glaces", "Nougat Glacé", "Parfait glacé artisanal aux amandes caramélisées et fruits confits", "600 DA"),
    ("Desserts & Glaces", "Délice Glacé aux Fruits Frais", "Coupe de sorbets artisanaux accompagnée de fruits frais de saison", "650 DA"),
    ("Desserts & Glaces", "Gourmande Glacé au Spéculoos & Chocolat", "Coupe glacée artisanale, éclats de spéculoos et sauce chocolat chaud", "700 DA"),

    # 9. Boissons (16)
    ("Boissons", "Mojito", "Menthe fraîche pilée, citron vert, sucre de canne et eau pétillante", "450 DA"),
    ("Boissons", "Piña Colada", "Création onctueuse à l'ananas frais et crème de coco", "550 DA"),
    ("Boissons", "Paradise", "Cocktail signature maison aux fruits tropicaux frais et menthe", "550 DA"),
    ("Boissons", "Cocktail Hawaii", "Mélange rafraîchissant de fruits exotiques et notes de grenadine", "500 DA"),
    ("Boissons", "Cocktail Fruits de Saison", "Smoothie vitaminé mixé à partir des meilleurs fruits du marché", "500 DA"),
    ("Boissons", "Jus de Citron", "Citrons frais pressés à la minute, légèrement sucré", "350 DA"),
    ("Boissons", "Jus d'Orange", "Oranges fraîches pressées à la minute", "350 DA"),
    ("Boissons", "Jus de Banane", "Onctueux velouté de banane fraîche au lait", "400 DA"),
    ("Boissons", "Datte The Light", "Smoothie gourmand aux dattes Deglet Nour et lait frais", "500 DA"),
    ("Boissons", "Canette", "Boisson gazeuse fraîche au choix (33cl)", "200 DA"),
    ("Boissons", "Soda 1L", "Bouteille de boisson gazeuse fraîche (1L)", "300 DA"),
    ("Boissons", "Jus 1L", "Bouteille de jus de fruits frais (1L)", "350 DA"),
    ("Boissons", "Eau", "Bouteille d'eau minérale fraîche", "100 DA"),
    ("Boissons", "Café Capsules (Caps - Italy)", "Espresso italien aromatique en capsule", "250 DA"),
    ("Boissons", "Café Nespresso - L'Or", "Grand cru espresso Nespresso L'Or", "250 DA"),
    ("Boissons", "Thé Infusion", "Infusion parfumée à la menthe fraîche ou verveine", "250 DA"),
]

# Also check if restaurant.db has any custom prices/descriptions to preserve by dish name
legacy_lookup = {}
legacy_db = "/home/vengun/paradise_qr_system/restaurant.db"
if os.path.exists(legacy_db) and os.path.getsize(legacy_db) > 1024:
    try:
        lconn = sqlite3.connect(legacy_db)
        cols = [r[1] for r in lconn.execute("PRAGMA table_info(menu_items)").fetchall()]
        if "name" in cols and "price" in cols:
            desc_col = "description" if "description" in cols else "''"
            for r in lconn.execute(f"SELECT name, {desc_col}, price FROM menu_items").fetchall():
                legacy_lookup[r[0].strip().lower()] = (r[1], str(r[2]))
        lconn.close()
    except Exception:
        pass

conn = sqlite3.connect(DB_PATH)
cur = conn.cursor()
cur.execute("DELETE FROM menu_items")

for cat, name, desc, price in FULL_PARADISE_MENU:
    if name.strip().lower() in legacy_lookup:
        ldesc, lprice = legacy_lookup[name.strip().lower()]
        if ldesc:
            desc = ldesc
        if lprice:
            price = lprice if "DA" in lprice else f"{lprice} DA"
    cur.execute(
        "INSERT INTO menu_items (category, name, description, price, image_url, available) VALUES (?, ?, ?, ?, '', 1)",
        (cat, name, desc, price),
    )

conn.commit()
total = cur.execute("SELECT COUNT(*) FROM menu_items").fetchone()[0]
cats = cur.execute("SELECT COUNT(DISTINCT category) FROM menu_items").fetchone()[0]
conn.close()
print(f"OK: Carte complete installee -> {total} articles repartis sur {cats} categories !")
