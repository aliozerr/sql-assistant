---
title: "Text-to-SQL Model Değerlendirme Raporu (v2)"
subtitle: "Doğruluk · Verimlilik · Hata Analizi — 4 model × 2 veritabanı × 150 soru"
geometry: margin=2cm
fontsize: 10pt
---

# Text-to-SQL Model Değerlendirme Raporu (v2)

Bu rapor, doğal dildeki analitik soruları **salt-okunur SQL**'e çeviren sistemin dört dil
modeliyle iki veritabanı üzerindeki performansını ölçer. İlk koşudan (v1) sonra üç
iyileştirme yapıldı — **(1)** şema bağlamına **kolon örnek-değerleri**, **(2)** sistem
prompt'una **tip/değer/partition kuralları**, **(3)** değerlendiricide **sayısal-string
karşılaştırma düzeltmesi** — ve bu rapor bu **v2 (düzeltilmiş)** sonuçlarını sunar.

Her soru için modelin SQL'i, el yazımı **referans (gold) SQL** ile **sonuç düzeyinde**
karşılaştırılır (SQL metni değil); ayrıca her sorgunun **verimliliği** (PostgreSQL'de
`EXPLAIN ANALYZE BUFFERS` ile süre/maliyet/bellek) ölçülür.

---

## 1. Yönetici Özeti

- **Doğruluk belirgin arttı.** Örnek-değerler + kurallar pagila'da (zor, kompozisyonel
  veritabanı) **+9…+19 puan** kazandırdı; değerlendirme düzeltmesi yuvarlama kaynaklı
  yanlış-negatifleri kurtardı. **deepseek-v4-pro northwind'de %100**'e ulaştı.
- **Hatalar sözdizimsel değil anlamsal.** Neredeyse hiç geçersiz/çalışmayan SQL yok;
  başarısızlıklar "çalışan ama yanlış" sınıfında — ve bunların önemli kısmı ya
  **değerlendirme** ya da **veri-kalitesi** artefaktı.
- **Üretilen SQL ideale yakın verimli.** Medyanda model SQL'i gold kadar hızlı (~2–3 ms)
  ve aynı I/O'yu (~0.95 MB) kullanıyor.
- **En istikrarlı model: mimo-v2.5-pro** (pagila lideri); **en hızlı/değerli:
  deepseek-v4-flash**; deepseek-v4-pro en doğru ama en yavaş.

### Genel doğruluk (v2, düzeltilmiş grading)

![Genel doğruluk](report_assets/01_overall_accuracy.png)

| Model | northwind | pagila |
|---|---|---|
| deepseek-v4-pro | **100.0%** | 86.7% |
| deepseek-v4-flash | 96.7% | 88.7% |
| mimo-v2.5-pro | 96.0% | **90.0%** |
| mimo-v2.5 | 92.0% | 84.0% |

---

## 2. Yöntem

**Notlama.** Gold `canonical_sql` bağlı veritabanında canlı çalıştırılır; sonucu yer
gerçeğidir. Karşılaştırma **kolon adı/sırasından bağımsız**, **sayısal toleranslı**
(2 ondalık, sayısal-string'ler değerle kıyaslanır), satır sayısı eşleşmek zorunda; sıralı
sorularda pozisyon-pozisyon.

**Veri kümeleri.** northwind (SQLite, 150 case, 50/50/50) ve pagila (PostgreSQL, 150,
50/50/50). Her ikisi join / group by / having / alt-sorgu / **CTE** / **window** /
self-join / anti-join / correlated / tarih / sıralama kapsar ve **zıt çiftler** içerir
(en ucuz↔en pahalı, en az↔en çok kiralanan…).

**Modeller.** deepseek-v4-pro, deepseek-v4-flash, mimo-v2.5 (Xiaomi MiMo), mimo-v2.5-pro
— hepsi OpenAI-uyumlu uç nokta.

**Koşu.** 4 model × 2 dataset × 150 case = **1.200 case-run**, her case **1 tur**
(`--repeats 1`). Her case için **tam** gold+model sonuç satırları JSONL trace'e yazıldı
(manuel denetim için).

**v1 → v2 değişiklikleri.** (1) Şema keşfi düşük-kardinaliteli kolonların distinct
değerlerini çekiyor (`rating∈{G,PG,…}`, `active∈{0,1}`) → prompt'a `example_values`;
(2) prompt kuralları: kolon tipine saygı (flag'i `=1` ile filtrele, `'yes'` uydurma),
partition tablolarını birleştirme, çıktı grain'i; (3) grading: Postgres NUMERIC değerleri
string'e çevrildiğinden karşılaştırıcı sayısal toleransı uygulayamıyordu — düzeltildi.

---

## 3. Doğruluk Analizi

### 3.1 Zorluk seviyesine göre (pagila)

![Zorluk kırılımı](report_assets/02_difficulty_pagila.png)

Doğruluk kolay→zor düzenli düşüyor (kalibrasyon anlamlı). Kolayda dört model ~%96–100;
ayrım **orta/zor**'da açılıyor.

### 3.2 SQL özelliğine göre (pagila, 4 model ortalaması)

![Tag kırılımı](report_assets/03_tags_pagila.png)

En zorlayanlar **window function, tarih, sıralama/limit ve CTE**; en güveniliri filter,
projection, having, distinct, correlated subquery. Window'daki düşüklüğün bir kısmı gerçek
mantık değil **çıktı-format** farkı (aşağıda).

### 3.3 İyileştirmelerin payı (pagila: baz → örnek-değerler → grading)

![İlerleme](report_assets/04_progression_pagila.png)

| Model | v1 (baz) | v2 (örnek-değer+kural) | v2 + grading | Toplam Δ |
|---|---|---|---|---|
| deepseek-v4-flash | 70.0 | 88.0 | **88.7** | **+18.7** |
| deepseek-v4-pro | 76.0 | 85.3 | **86.7** | +10.7 |
| mimo-v2.5-pro | 80.7 | 86.0 | **90.0** | +9.3 |
| mimo-v2.5 | 75.3 | 84.0 | **84.0** | +8.7 |

Asıl sıçrama **örnek-değerler + kurallardan** (v1→v2); grading düzeltmesi yuvarlama
ıskalarını ekledi.

---

## 4. Hata Analizi

### 4.1 Outcome dağılımı (pagila, düzeltilmiş)

![Outcome matrisi](report_assets/07_outcomes.png)

Başarısızlıkların **neredeyse tamamı `wrong_result`** (çalışan ama yanlış); `no_sql`/
`exec_error` parmakla sayılır, **read-only ihlali (`invalid_sql`) sıfır** — güvenlik
sözleşmesi %100 korundu.

### 4.2 Başarısızlıkların dört kaynağı

pagila'daki başarısızlıkları trace'ten inceleyince dört farklı kategori çıktı:

**(a) Gerçek model hatası** — yanlış join/agregasyon yanlış değer üretiyor. Örnek:
```
hard_top3_countries_by_revenue  (mimo-v2.5)
  GOLD : India 6630.27, China 5802.73, United States 4110.32
  MODEL: India  320.19, China  198.53, Russian Federation 168.57
```
Model ülkeleri doğru sıralamış (India, China) ama geliri ~1/20'si — yanlış/eksik join yolu.

```
hard_lowest_revenue_category  (mimo-v2.5)
  GOLD : Comedy 9181.93
  MODEL: Foreign 415.06     ← hem kategori hem değer tamamen yanlış
```

**(b) Değerlendirme artefaktı — DÜZELTİLDİ.** Postgres NUMERIC → `Decimal` → string'e
çevriliyordu; karşılaştırıcı bunları karakter karakter kıyaslayıp **doğru ama yuvarlanmış**
cevabı yanlış sayıyordu:
```
hard_percentage_unreturned_rentals
  GOLD : 1.14061331338818249813
  MODEL: 1.14   ← cevap DOĞRU, model %'yi 2 haneye yuvarlamış
```
Düzeltme model başına **~2–6 case** kurtardı.

**(c) Veri-kalitesi artefaktı — `store`.** Bu çalışmada yüklenen pagila kopyasının `store`
tablosu **500 satır** (standart 2) ve store_id'ler tablolar arası **tutarsız**
(`staff→store 25/33`, `inventory/customer→store 1/2`). Bu yüzden "mağaza başına gelir" tipi
**15 case** gold ile model farklı (ama ikisi de kendi join yolunda geçerli) sonuç veriyor —
bu bir **model hatası değil**, veri tutarsızlığı. Gerçek doğruluk bu kadar daha yüksek.

**(d) Yorum belirsizliği.** "En az kiralanan film" → model hiç kiralanmamış filmi (0)
veriyor, gold kiralananlar içindeki en azı (4); "her mağaza" → boş mağazaları dahil etmek.
Modelin okuması savunulabilir.

> **Sonuç:** Raporlanan pagila doğrulukları (84–90%) bile **alt sınır** — (b),(c),(d)
> düşüldüğünde gerçek semantik doğruluk daha yüksek; saf "model mantık hatası" düşük.

### 4.3 Doğru çözülmüş zor örnek
```
hard_customers_above_avg_spend (mimo-v2.5-pro, PASS)
  "Ortalama müşteri harcamasının üzerinde harcayan müşteriler?"
  WITH customer_spend AS (SELECT customer_id, SUM(amount) AS total_spend
     FROM payment GROUP BY customer_id)
  SELECT customer_id, total_spend FROM customer_spend
  WHERE total_spend > (SELECT AVG(total_spend) FROM customer_spend)
  ORDER BY total_spend DESC;   ← CTE + alt-sorgu doğru kurulmuş
```

---

## 5. Verimlilik Analizi (pagila)

İki ayrı "süre": **uçtan-uca gecikme** (3.7–6.8 sn, neredeyse tamamı model API çağrısı) ve
**SQL yürütme süresi** (~ms, verimlilik buradan).

![Verimlilik](report_assets/05_efficiency.png)

- **SQL yürütme süresi:** model ve gold ~**2–3 ms** — pratikte eşit. Model SQL'i el yazımı
  kadar hızlı çalışıyor.
- **Plan maliyeti / I/O:** medyanda model ≈ gold (cost ~eşit, okunan veri ~0.95 MB aynı).
- **Çalışma belleği (work_mem):** model sıralama/hash gereken sorgularda gold'un ~2 katı
  geçici bellek tutabiliyor (gereksiz sıralama/alt-sorgu); medyanda fark küçük.
- **Kuyrukta patolojik plan:** nadiren çok ağır (en uç: bir mimo sorgusu gold'un **38×**
  maliyeti) — "ortalama iyi, nadiren çok kötü".

![Gecikme](report_assets/06_latency.png)

**deepseek-v4-pro** uçtan-uca ~2 kat yavaş (~6.8 sn) ama ekstra doğruluk getirmiyor →
hız/maliyet açısından zayıf; **mimo'lar ~3.7 sn** ile hem hızlı hem doğru.

---

## 6. Çıkarımlar

1. **Şema bağlamını zenginleştirmek en yüksek getiri.** Örnek-değerler + tip/partition
   kuralları tek başına pagila'da +5…+18 puan — modelin "şemayı tahmin etme" hatalarını
   (`'yes'` vs `1`, partition çift-sayım) kesti.
2. **Değerlendirme tasarımı sonucu etkiliyor.** Sayısal-string hatası düzeltilmeden gerçek
   doğruluk olduğundan düşük görünüyordu; tam trace tutmak bunu yakalamayı sağladı.
3. **Model seçimi göreve bağlı:** mimo-v2.5-pro genel en istikrarlı; deepseek-v4-flash en
   iyi hız/doğruluk dengesi; deepseek-v4-pro en doğru ama pahalı.
4. **Üretilen SQL optimize:** yürütme ve I/O'da gold'la başa baş.

## 7. Kısıtlar

- **Tek tur (`repeats=1`)** — model determinist değil; `repeats=3` çoğunluk-oyu gürültüyü
  azaltır.
- **pagila `store` veri tutarsızlığı** (bu kopya) — birkaç store-case'i spurious başarısız;
  temiz bir pagila ile pagila skorları daha da yüksek olur.
- **Verimlilik yalnız PostgreSQL'de** (SQLite EXPLAIN muhasebesi sunmuyor).
- **Değerlendirme katılığı** — "mantık doğru, format/yorum farklı" durumlar (ay `1` vs
  `2022-01`, "en az"=0) hâlâ yanlış sayılabiliyor; gerçek doğruluk üst sınırı daha yüksek.

---

*4 model × 2 dataset × 150 case (tek tur) koşusundan üretildi. Sayılar `benchmark_reports_v2/`
CSV + JSONL trace dosyalarından, v2-düzeltilmiş grading ile hesaplandı. Grafikler
`report_assets/` altındadır.*
