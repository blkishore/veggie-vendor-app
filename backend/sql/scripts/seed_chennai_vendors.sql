-- Idempotent, non-destructive SQL script to add 4 Chennai neighborhood sample vendors,
-- bilingual produce catalog items, vendor listings (41 items), and today's daily stock.
-- Compatible with SQLite, Turso libSQL, and PostgreSQL.
--
-- Usage:
--   backend\venv\Scripts\python.exe backend\db_pipeline.py run-sql --file sql/scripts/seed_chennai_vendors.sql --yes
--   (or GitHub Actions -> Database Pipeline -> action=run-sql, sql_file=sql/scripts/seed_chennai_vendors.sql, confirm=RUN_SQL)
--
-- Default login password for sample vendor accounts below: Vendor@2026

-- 1) Sample Vendor Users (phone + role unique)
INSERT INTO users (name, phone, password_hash, role, created_at)
SELECT 'Senthil Nathan', '9840100001', 'scrypt:32768:8:1$KgOVoLcmsuDXNnXG$57ca473ccac25ad3570404344b589dbfe1dd68ff99b2b852f286f3947c53841287c97267ddf644eeeb48f110f74177047c7cf4484441aa0a4f19973f6399b3aa', 'vendor', CURRENT_TIMESTAMP
WHERE NOT EXISTS (SELECT 1 FROM users WHERE phone = '9840100001' AND role = 'vendor');

INSERT INTO users (name, phone, password_hash, role, created_at)
SELECT 'Lakshmi Narayanan', '9840100002', 'scrypt:32768:8:1$KgOVoLcmsuDXNnXG$57ca473ccac25ad3570404344b589dbfe1dd68ff99b2b852f286f3947c53841287c97267ddf644eeeb48f110f74177047c7cf4484441aa0a4f19973f6399b3aa', 'vendor', CURRENT_TIMESTAMP
WHERE NOT EXISTS (SELECT 1 FROM users WHERE phone = '9840100002' AND role = 'vendor');

INSERT INTO users (name, phone, password_hash, role, created_at)
SELECT 'Saravanan Pazhamudir', '9840100003', 'scrypt:32768:8:1$KgOVoLcmsuDXNnXG$57ca473ccac25ad3570404344b589dbfe1dd68ff99b2b852f286f3947c53841287c97267ddf644eeeb48f110f74177047c7cf4484441aa0a4f19973f6399b3aa', 'vendor', CURRENT_TIMESTAMP
WHERE NOT EXISTS (SELECT 1 FROM users WHERE phone = '9840100003' AND role = 'vendor');

INSERT INTO users (name, phone, password_hash, role, created_at)
SELECT 'Deepa Krishnan', '9840100004', 'scrypt:32768:8:1$KgOVoLcmsuDXNnXG$57ca473ccac25ad3570404344b589dbfe1dd68ff99b2b852f286f3947c53841287c97267ddf644eeeb48f110f74177047c7cf4484441aa0a4f19973f6399b3aa', 'vendor', CURRENT_TIMESTAMP
WHERE NOT EXISTS (SELECT 1 FROM users WHERE phone = '9840100004' AND role = 'vendor');

-- 2) Sample Vendor Profiles
INSERT INTO vendors (user_id, name, phone, location_lat, location_lng, cart_qr_code, available, is_mobile, opening_hours, category, rating, trust_score, timezone, upi_id, created_at)
SELECT u.id, 'Koyambedu Fresh Mart', '9840100001', 13.0694, 80.1948, 'CHN-KOY-01', TRUE, FALSE, '06:00-21:30', 'vegetable', 4.8, 5.0, 'Asia/Kolkata', 'koyambedufresh@okaxis', CURRENT_TIMESTAMP
FROM users u
WHERE u.phone = '9840100001' AND u.role = 'vendor'
  AND NOT EXISTS (SELECT 1 FROM vendors WHERE phone = '9840100001');

INSERT INTO vendors (user_id, name, phone, location_lat, location_lng, cart_qr_code, available, is_mobile, opening_hours, category, rating, trust_score, timezone, upi_id, created_at)
SELECT u.id, 'Mylapore Keerai & Greens Cart', '9840100002', 13.0339, 80.2697, 'CHN-MYL-02', TRUE, TRUE, '06:30-13:00', 'vegetable', 4.7, 5.0, 'Asia/Kolkata', 'mylaporegreens@okicici', CURRENT_TIMESTAMP
FROM users u
WHERE u.phone = '9840100002' AND u.role = 'vendor'
  AND NOT EXISTS (SELECT 1 FROM vendors WHERE phone = '9840100002');

INSERT INTO vendors (user_id, name, phone, location_lat, location_lng, cart_qr_code, available, is_mobile, opening_hours, category, rating, trust_score, timezone, upi_id, created_at)
SELECT u.id, 'T. Nagar Fruit Paradise', '9840100003', 13.0418, 80.2341, 'CHN-TNG-03', TRUE, FALSE, '08:00-22:00', 'fruits', 4.9, 5.0, 'Asia/Kolkata', 'tnagarfruits@ybl', CURRENT_TIMESTAMP
FROM users u
WHERE u.phone = '9840100003' AND u.role = 'vendor'
  AND NOT EXISTS (SELECT 1 FROM vendors WHERE phone = '9840100003');

INSERT INTO vendors (user_id, name, phone, location_lat, location_lng, cart_qr_code, available, is_mobile, opening_hours, category, rating, trust_score, timezone, upi_id, created_at)
SELECT u.id, 'Velachery Daily Essentials & Veg', '9840100004', 12.9759, 80.2212, 'CHN-VEL-04', TRUE, TRUE, '07:00-22:00', 'other', 4.6, 5.0, 'Asia/Kolkata', 'velacheryfresh@okhdfcbank', CURRENT_TIMESTAMP
FROM users u
WHERE u.phone = '9840100004' AND u.role = 'vendor'
  AND NOT EXISTS (SELECT 1 FROM vendors WHERE phone = '9840100004');

-- 3) Bilingual Produce Master Catalog
INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Tomato', 'தக்காளி', 'टमाटर', 'thakkali,thakkaali,tamatar,tomato', 'kg', 'vegetable'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Tomato');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Onion', 'வெங்காயம்', 'प्याज', 'vengayam,ulli,pyaz,pyaaz,onion', 'kg', 'vegetable'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Onion');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Small Onion', 'சின்ன வெங்காயம்', 'छोटा प्याज', 'chinna vengayam,sambar vengayam,shallots,small onion', 'kg', 'vegetable'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Small Onion');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Potato', 'உருளைக்கிழங்கு', 'आलू', 'urulaikizhangu,urulai,aloo,alu,potato', 'kg', 'vegetable'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Potato');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Carrot', 'கேரட்', 'गाजर', 'carrot,carat,kerat,gajar', 'kg', 'vegetable'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Carrot');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Beans', 'பீன்ஸ்', 'बीन्स', 'beans,french beans,phali', 'kg', 'vegetable'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Beans');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Brinjal', 'கத்தரிக்காய்', 'बैंगन', 'kathirikai,kathirikkai,baingan,eggplant,brinjal', 'kg', 'vegetable'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Brinjal');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Ladies Finger', 'வெண்டைக்காய்', 'भिंडी', 'vendakkai,vendakai,bhindi,okra,ladies finger', 'kg', 'vegetable'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Ladies Finger');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Drumstick', 'முருங்கைக்காய்', 'सहजन', 'murungaikkai,murungai,sahjan,drumstick', 'kg', 'vegetable'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Drumstick');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Green Chilli', 'பச்சை மிளகாய்', 'हरी मिर्च', 'pachai milagai,milagai,hari mirch,mirchi,green chilli', 'kg', 'vegetable'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Green Chilli');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Raw Banana', 'வாழைக்காய்', 'कच्चा केला', 'vazhaikkai,vazhakkai,kachcha kela,plantain,raw banana', 'piece', 'vegetable'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Raw Banana');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Coriander', 'கொத்தமல்லி', 'धनिया', 'kothamalli,malli,dhania,coriander,cilantro', 'bunch', 'vegetable'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Coriander');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Curry Leaves', 'கறிவேப்பிலை', 'कड़ी पत्ता', 'kariveppilai,karuveppilai,kadi patta,curry leaves', 'bunch', 'vegetable'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Curry Leaves');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Mint', 'புதினா', 'पुदीना', 'pudina,puthina,mint', 'bunch', 'vegetable'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Mint');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Spinach', 'பசலைக்கீரை', 'पालक', 'palak,pasalai keerai,keerai,spinach', 'bunch', 'vegetable'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Spinach');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Ginger', 'இஞ்சி', 'अदरक', 'inji,adrak,ginger', 'kg', 'vegetable'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Ginger');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Garlic', 'பூண்டு', 'लहसुन', 'poondu,vellapoondu,lahsun,garlic', 'kg', 'vegetable'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Garlic');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Bitter Gourd', 'பாகற்காய்', 'करेला', 'pavakkai,pagarkai,karela,bitter gourd', 'kg', 'vegetable'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Bitter Gourd');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Cauliflower', 'காலிஃபிளவர்', 'फूल गोभी', 'cauliflower,gobhi,phool gobhi', 'piece', 'vegetable'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Cauliflower');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Cabbage', 'முட்டைகோஸ்', 'पत्ता गोभी', 'muttaikose,patta gobhi,cabbage', 'kg', 'vegetable'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Cabbage');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Lemon', 'எலுமிச்சை', 'नींबू', 'elumichai,nimbu,lemon,lime', 'piece', 'vegetable'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Lemon');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Banana', 'வாழைப்பழம்', 'केला', 'vazhaipazham,yelakki,poovan,kela,banana', 'bunch', 'fruits'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Banana');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Apple', 'ஆப்பிள்', 'सेब', 'apple,aappil,seb', 'kg', 'fruits'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Apple');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Pomegranate', 'மாதுளை', 'अनार', 'madhulai,mathulai,anar,pomegranate', 'kg', 'fruits'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Pomegranate');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Guava', 'கொய்யா', 'अमरूद', 'koyya,amrood,guava', 'kg', 'fruits'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Guava');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Grapes', 'திராட்சை', 'अंगूर', 'thiratchai,angoor,grapes', 'kg', 'fruits'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Grapes');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Watermelon', 'தர்பூசணி', 'तरबूज', 'tharpoosani,tarbooz,watermelon', 'kg', 'fruits'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Watermelon');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Orange', 'ஆரஞ்சு', 'संतरा', 'orange,santara', 'kg', 'fruits'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Orange');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Papaya', 'பப்பாளி', 'पपीता', 'pappali,papita,papaya', 'kg', 'fruits'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Papaya');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Coconut', 'தேங்காய்', 'नारियल', 'thengai,nariyal,coconut', 'piece', 'fruits'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Coconut');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Tender Coconut', 'இளநீர்', 'नारियल पानी', 'elaneer,ilaneer,tender coconut', 'piece', 'fruits'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Tender Coconut');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Eggs', 'முட்டை', 'अंडा', 'egg,eggs,muttai,anda', 'piece', 'essentials'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Eggs');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Milk', 'பால்', 'दूध', 'paal,doodh,milk', 'liter', 'essentials'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Milk');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Curd', 'தயிர்', 'दही', 'thayir,dahi,curd', 'pack', 'essentials'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Curd');

INSERT INTO products (name, name_ta, name_hi, common_spellings, unit, category)
SELECT 'Paneer', 'பன்னீர்', 'पनीर', 'paneer,panir', 'pack', 'essentials'
WHERE NOT EXISTS (SELECT 1 FROM products WHERE name = 'Paneer');

-- 4) Vendor Catalog Listings (41 listings across the 4 Chennai stalls)
INSERT INTO vendor_products (vendor_id, product_id, price, available, stock)
SELECT v.id, p.id, spec.price, TRUE, spec.stock
FROM (
  SELECT '9840100001' AS phone, 'Tomato' AS pname, 40.0 AS price, 45.0 AS stock
  UNION ALL SELECT '9840100001', 'Onion', 58.0, 60.0
  UNION ALL SELECT '9840100001', 'Small Onion', 85.0, 20.0
  UNION ALL SELECT '9840100001', 'Potato', 36.0, 50.0
  UNION ALL SELECT '9840100001', 'Carrot', 48.0, 25.0
  UNION ALL SELECT '9840100001', 'Beans', 65.0, 18.0
  UNION ALL SELECT '9840100001', 'Brinjal', 42.0, 22.0
  UNION ALL SELECT '9840100001', 'Ladies Finger', 38.0, 20.0
  UNION ALL SELECT '9840100001', 'Drumstick', 82.0, 15.0
  UNION ALL SELECT '9840100001', 'Green Chilli', 68.0, 10.0
  UNION ALL SELECT '9840100001', 'Raw Banana', 12.0, 40.0
  UNION ALL SELECT '9840100002', 'Coriander', 15.0, 60.0
  UNION ALL SELECT '9840100002', 'Curry Leaves', 10.0, 80.0
  UNION ALL SELECT '9840100002', 'Mint', 15.0, 50.0
  UNION ALL SELECT '9840100002', 'Spinach', 20.0, 40.0
  UNION ALL SELECT '9840100002', 'Ginger', 155.0, 12.0
  UNION ALL SELECT '9840100002', 'Garlic', 185.0, 10.0
  UNION ALL SELECT '9840100002', 'Bitter Gourd', 50.0, 16.0
  UNION ALL SELECT '9840100002', 'Cauliflower', 44.0, 20.0
  UNION ALL SELECT '9840100002', 'Cabbage', 38.0, 22.0
  UNION ALL SELECT '9840100002', 'Lemon', 5.0, 100.0
  UNION ALL SELECT '9840100003', 'Banana', 60.0, 35.0
  UNION ALL SELECT '9840100003', 'Apple', 175.0, 25.0
  UNION ALL SELECT '9840100003', 'Pomegranate', 150.0, 20.0
  UNION ALL SELECT '9840100003', 'Guava', 65.0, 25.0
  UNION ALL SELECT '9840100003', 'Grapes', 135.0, 20.0
  UNION ALL SELECT '9840100003', 'Watermelon', 28.0, 55.0
  UNION ALL SELECT '9840100003', 'Orange', 72.0, 28.0
  UNION ALL SELECT '9840100003', 'Papaya', 48.0, 24.0
  UNION ALL SELECT '9840100003', 'Coconut', 30.0, 45.0
  UNION ALL SELECT '9840100003', 'Tender Coconut', 45.0, 40.0
  UNION ALL SELECT '9840100004', 'Tomato', 42.0, 30.0
  UNION ALL SELECT '9840100004', 'Onion', 60.0, 35.0
  UNION ALL SELECT '9840100004', 'Potato', 38.0, 30.0
  UNION ALL SELECT '9840100004', 'Eggs', 7.0, 120.0
  UNION ALL SELECT '9840100004', 'Milk', 54.0, 30.0
  UNION ALL SELECT '9840100004', 'Curd', 40.0, 25.0
  UNION ALL SELECT '9840100004', 'Paneer', 95.0, 18.0
  UNION ALL SELECT '9840100004', 'Raw Banana', 12.0, 30.0
  UNION ALL SELECT '9840100004', 'Coconut', 32.0, 30.0
  UNION ALL SELECT '9840100004', 'Banana', 62.0, 25.0
) AS spec
JOIN vendors v ON v.phone = spec.phone
JOIN products p ON p.name = spec.pname
WHERE NOT EXISTS (
  SELECT 1 FROM vendor_products vp WHERE vp.vendor_id = v.id AND vp.product_id = p.id
);

-- 5) Initial Daily Stock Entries for Today
INSERT INTO daily_stock (vendor_id, product_id, stock_date, purchased_qty, unit_cost, sold_qty, unit_price)
SELECT v.id, p.id, CURRENT_DATE, spec.purchased_qty, spec.unit_cost, 0.0, spec.unit_price
FROM (
  SELECT '9840100001' AS phone, 'Tomato' AS pname, 45.0 AS purchased_qty, 28.0 AS unit_cost, 40.0 AS unit_price
  UNION ALL SELECT '9840100001', 'Onion', 60.0, 44.0, 58.0
  UNION ALL SELECT '9840100001', 'Small Onion', 20.0, 68.0, 85.0
  UNION ALL SELECT '9840100001', 'Potato', 50.0, 26.0, 36.0
  UNION ALL SELECT '9840100001', 'Carrot', 25.0, 36.0, 48.0
  UNION ALL SELECT '9840100001', 'Beans', 18.0, 50.0, 65.0
  UNION ALL SELECT '9840100001', 'Brinjal', 22.0, 30.0, 42.0
  UNION ALL SELECT '9840100001', 'Ladies Finger', 20.0, 28.0, 38.0
  UNION ALL SELECT '9840100001', 'Drumstick', 15.0, 62.0, 82.0
  UNION ALL SELECT '9840100001', 'Green Chilli', 10.0, 48.0, 68.0
  UNION ALL SELECT '9840100001', 'Raw Banana', 40.0, 8.0, 12.0
  UNION ALL SELECT '9840100002', 'Coriander', 60.0, 8.0, 15.0
  UNION ALL SELECT '9840100002', 'Curry Leaves', 80.0, 5.0, 10.0
  UNION ALL SELECT '9840100002', 'Mint', 50.0, 8.0, 15.0
  UNION ALL SELECT '9840100002', 'Spinach', 40.0, 12.0, 20.0
  UNION ALL SELECT '9840100002', 'Ginger', 12.0, 125.0, 155.0
  UNION ALL SELECT '9840100002', 'Garlic', 10.0, 150.0, 185.0
  UNION ALL SELECT '9840100002', 'Bitter Gourd', 16.0, 38.0, 50.0
  UNION ALL SELECT '9840100002', 'Cauliflower', 20.0, 30.0, 44.0
  UNION ALL SELECT '9840100002', 'Cabbage', 22.0, 25.0, 38.0
  UNION ALL SELECT '9840100002', 'Lemon', 100.0, 3.0, 5.0
  UNION ALL SELECT '9840100003', 'Banana', 35.0, 42.0, 60.0
  UNION ALL SELECT '9840100003', 'Apple', 25.0, 130.0, 175.0
  UNION ALL SELECT '9840100003', 'Pomegranate', 20.0, 118.0, 150.0
  UNION ALL SELECT '9840100003', 'Guava', 25.0, 46.0, 65.0
  UNION ALL SELECT '9840100003', 'Grapes', 20.0, 100.0, 135.0
  UNION ALL SELECT '9840100003', 'Watermelon', 55.0, 18.0, 28.0
  UNION ALL SELECT '9840100003', 'Orange', 28.0, 52.0, 72.0
  UNION ALL SELECT '9840100003', 'Papaya', 24.0, 32.0, 48.0
  UNION ALL SELECT '9840100003', 'Coconut', 45.0, 22.0, 30.0
  UNION ALL SELECT '9840100003', 'Tender Coconut', 40.0, 32.0, 45.0
  UNION ALL SELECT '9840100004', 'Tomato', 30.0, 30.0, 42.0
  UNION ALL SELECT '9840100004', 'Onion', 35.0, 45.0, 60.0
  UNION ALL SELECT '9840100004', 'Potato', 30.0, 28.0, 38.0
  UNION ALL SELECT '9840100004', 'Eggs', 120.0, 5.8, 7.0
  UNION ALL SELECT '9840100004', 'Milk', 30.0, 48.0, 54.0
  UNION ALL SELECT '9840100004', 'Curd', 25.0, 33.0, 40.0
  UNION ALL SELECT '9840100004', 'Paneer', 18.0, 78.0, 95.0
  UNION ALL SELECT '9840100004', 'Raw Banana', 30.0, 8.0, 12.0
  UNION ALL SELECT '9840100004', 'Coconut', 30.0, 22.0, 32.0
  UNION ALL SELECT '9840100004', 'Banana', 25.0, 44.0, 62.0
) AS spec
JOIN vendors v ON v.phone = spec.phone
JOIN products p ON p.name = spec.pname
WHERE NOT EXISTS (
  SELECT 1 FROM daily_stock ds
  WHERE ds.vendor_id = v.id AND ds.product_id = p.id AND ds.stock_date = CURRENT_DATE
);
