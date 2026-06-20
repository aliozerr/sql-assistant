# Text-to-SQL Model Değerlendirme Raporu

**SQL Assistant — Doğal dil → SQL üretiminde model karşılaştırması**

Bu rapor, doğal dilde sorulan analitik soruları **salt-okunur (read-only) SQL**'e çeviren
sistemin, dört farklı dil modeliyle iki ayrı veritabanı üzerindeki performansını
karşılaştırır. Değerlendirme; **doğruluk** (üretilen SQL'in sonucu doğru mu),
**verimlilik** (üretilen SQL ne kadar optimize) ve **maliyet/gecikme** eksenlerinde,
her soru için **el yazımı referans (gold) SQL** ile karşılaştırma yapılarak yürütülmüştür.

---

## 1. Yöntem (Methodology)

### 1.1 Ne ölçüyoruz
Sistem her soru için gerçek üretim hattını (`run_sql_pipeline_skeleton`) çalıştırır: model
SQL üretir, SQL **read-only doğrulayıcıdan** geçer, bağlı veritabanında sınırlı şekilde
yürütülür. Değerlendirme şunları kıyaslar:

- **Execution accuracy (yürütme doğruluğu):** Modelin SQL'inin **sonucu**, sorunun
  `canonical_sql` (gold) sonucuyla eşleşiyor mu? SQL metni değil, **dönen satırlar**
  kıyaslanır — iki farklı ama doğru sorgu eşit kabul edilir.
- **Verimlilik (efficiency):** PostgreSQL'de hem model hem gold SQL için
  `EXPLAIN (ANALYZE, BUFFERS)` çalıştırılır → tahmini plan maliyeti, gerçek süre,
  buffer/IO trafiği, tepe `work_mem`. SQLite'ta karşılaştırılabilir muhasebe olmadığından
  yalnız süre ölçülür.
- **Maliyet/gecikme:** Uçtan uca pipeline süresi (latency) ve case başına model çağrısı.

### 1.2 Notlama (grading)
Her soruda gold `canonical_sql`, bağlı veritabanında **canlı** çalıştırılır; sonucu yer
gerçeğidir (elle tutulan beklenen satır yoktur). Kıyas **kolon adı ve sırasından
bağımsızdır**, sayısal tolerans uygulanır (4 ondalık), tipler etiketlidir (`"1" ≠ 1`).
Satır sayısı eşleşmek zorundadır. Sıralı sorular (`top-N`) için pozisyon-pozisyon kıyas
yapılır.

### 1.3 Veri kümeleri
| Dataset | Motor | Case | Dağılım | İçerik |
|---|---|---|---|---|
| **northwind** | SQLite | 150 | 50 / 50 / 50 | Klasik Northwind; PascalCase, ``Order Details`` (boşluklu) |
| **pagila** | PostgreSQL | 150 | 50 / 50 / 50 | Pagila / DVD-rental; snake_case, daha kompozisyonel, **partition'lı** `payment` |

Her iki küme **kolay/orta/zor** olarak dengelidir ve şu SQL özelliklerini kapsar:
join, group by, having, alt sorgu, **CTE**, **window function**, self-join, anti-join,
correlated subquery, tarih mantığı, sıralama/limit. Her kümede **zıt çiftler** vardır
(en ucuz↔en pahalı, en kısa↔en uzun, en az↔en çok kiralanan…) — böylece modelin yalnız
bir uçta değil ters ifadede de çalıştığı görülür.

### 1.4 Modeller
| Etiket | default_model | Tip |
|---|---|---|
| deepseek-v4-pro | `deepseek-v4-pro` | OpenAI uyumlu |
| deepseek-v4-flash | `deepseek-v4-flash` | OpenAI uyumlu |
| mimo-v2.5 | `mimo-v2.5` (Xiaomi MiMo) | OpenAI uyumlu |
| mimo-v2.5-pro | `mimo-v2.5-pro` | OpenAI uyumlu |

### 1.5 Koşu yapılandırması
- **Tekrar:** her case **1 kez** (`--repeats 1`). Tek-tur, modelin determinist olmamasından
  dolayı ufak gürültü içerir; çoğunluk-oyu için `--repeats 3` ile tekrar koşulabilir.
- **Ölçek:** 4 model × 2 dataset × 150 case = **1.200 case-run**.
- Üretilen artefaktlar `benchmark_reports/` altında: model başına `.md` (kanıt raporu) +
  `.csv` (case başına metrik) + dataset başına `comparison_*.md`.

---

## 2. Genel Sonuçlar

### northwind (SQLite, 150 case)
| Model | Doğruluk | Kolay | Orta | Zor | Medyan latency | p95 latency |
|---|---|---|---|---|---|---|
| **deepseek-v4-pro** | **94.0%** | 98% | 94% | 90% | 8156 ms | 20578 ms |
| **deepseek-v4-flash** | **94.0%** | 100% | 98% | 84% | **3148 ms** | 8755 ms |
| mimo-v2.5-pro | 92.0% | 100% | 96% | 80% | 3348 ms | 5550 ms |
| mimo-v2.5 | 90.7% | 96% | 94% | 82% | 3481 ms | 6809 ms |

### pagila (PostgreSQL, 150 case)
| Model | Doğruluk | Kolay | Orta | Zor | Medyan latency | model/gold süre |
|---|---|---|---|---|---|---|
| **mimo-v2.5-pro** | **80.7%** | 96% | 82% | 64% | 3758 ms | 0.97× |
| deepseek-v4-pro | 76.0% | 96% | 68% | 64% | 8894 ms | 0.95× |
| mimo-v2.5 | 75.3% | 92% | 74% | 60% | 3802 ms | 0.93× |
| deepseek-v4-flash | 70.0% | 94% | 64% | 52% | 4483 ms | 1.00× |

> *"Medyan latency"* = uçtan-uca cevap süresi (neredeyse tamamı model API çağrısı).
> *"model/gold süre"* = üretilen SQL'in DB'de çalışma süresi ÷ gold SQL'in süresi; **0.93×
> ≈ gold'dan %7 hızlı**, **1.0× = aynı**. Mutlak ms/MB/KB değerleri ve açıklaması **Bölüm 6**'da.

**Okuma:**
- northwind görece kolaydır; tüm modeller %90–94 bandında, fark küçüktür.
- pagila belirgin daha zordur (daha çok join/CTE/window + partition'lı şema); doğruluk
  %70–81'e düşer ve **modeller arası sıralama değişir**.
- **En çarpıcı bulgu:** northwind'de başa baş olan deepseek, **pagila'da geriler**;
  **mimo-v2.5-pro her iki kümede de en istikrarlı** (northwind 92, pagila 81 — pagila'da
  lider).

---

## 3. Zorluk Seviyesine Göre Analiz

Doğruluk, kolay→zor gittikçe her modelde düzenli olarak düşer; bu, zorluk
kalibrasyonunun anlamlı olduğunu gösterir.

| | northwind kolay→zor | pagila kolay→zor |
|---|---|---|
| deepseek-v4-pro | 98 → 94 → **90** | 96 → 68 → **64** |
| deepseek-v4-flash | 100 → 98 → **84** | 94 → 64 → **52** |
| mimo-v2.5 | 96 → 94 → **82** | 92 → 74 → **60** |
| mimo-v2.5-pro | 100 → 96 → **80** | 96 → 82 → **64** |

- **Kolay sorularda** tüm modeller çok iyi (%92–100). Ayrım **orta ve zor** seviyede açılır.
- pagila zor tier'ı en sert ayraç: **%52–64**. Burada en iyi mimo-v2.5-pro ve deepseek-v4-pro
  (ikisi de %64); deepseek-v4-flash en zayıf (%52).
- deepseek-v4-flash northwind orta/kolayda çok güçlü (100/98) ama zorda düşüyor (84) —
  "hızlı/ucuz" varyantın kompozisyonel sorularda gold'a göre daha kırılgan olduğunu gösterir.

---

## 4. SQL Özelliğine (Tag) Göre Analiz — Neyin Zorladığı

Her case bir veya daha çok SQL özelliğiyle etiketlidir. Aşağıda **4 modelin ortalaması**
olarak, özellik bazında doğruluk (en zordan kolaya):

### northwind
| Özellik | Doğruluk | n |
|---|---|---|
| conditional (yüzde/CASE) | **33.3%** | 4/12 |
| window function | 78.1% | 50/64 |
| date (tarih mantığı) | 81.2% | 52/64 |
| cte | 81.8% | 72/88 |
| anti_join | 87.5% | 7/8 |
| join | 92.2% | 214/232 |
| aggregation | 93.8% | 334/356 |
| having | 96.4% | 27/28 |
| filter / projection | ~%100 | — |

### pagila
| Özellik | Doğruluk | n |
|---|---|---|
| **window function** | **28.6%** | 16/56 |
| date | 46.4% | 13/28 |
| order_by | 47.2% | 34/72 |
| limit | 50.0% | 34/68 |
| cte | 51.2% | 41/80 |
| join | 61.2% | 159/260 |
| group_by | 68.9% | 182/264 |
| aggregation | 77.7% | 320/412 |
| correlated_subquery | 91.7% | 11/12 |
| filter / having / projection | %94–100 | — |

**Çıkarımlar:**
- **En zorlayıcı özellik: window function** — pagila'da ortalama yalnız **%28.6**. Modeller
  running-total / partition-rank / LAG mantığını çoğu zaman doğru kuruyor ama **çıktı
  şeklini** (kolon, sıralama, format) tutturamıyor (bkz. Vaka 2).
- **Tarih ve sıralama/limit** pagila'da zayıf: tarih kırpma (`EXTRACT`/`DATE_TRUNC`) ve
  "en güncel yıl" mantığı + sıralı çıktı, gold ile birebir tutmayı zorlaştırıyor.
- **conditional (yüzde/CASE)** northwind'de çok düşük görünüyor ama bu yalnız **3 case
  (12 ölçüm)** — küçük örneklem; yine de net bir hata kalıbı var (bkz. Vaka 3).
- **filter, projection, having, distinct** her iki kümede neredeyse hatasız — temel
  işlemler güvenilir.

---

## 5. Hata Analizi (Failure Analysis)

### 5.1 Outcome dağılımı (her dataset, 4 model = 600 case-run)
| Sonuç | northwind | pagila |
|---|---|---|
| pass | 556 | 453 |
| **wrong_result** (çalıştı ama yanlış) | **42** | **142** |
| no_sql (SQL üretemedi) | 1 | 2 |
| exec_error (SQL çalışmadı) | 1 | 2 |
| pipeline_error | 0 | 1 |
| invalid_sql (read-only ihlali) | 0 | 0 |

**Kritik gözlem:** Hataların **neredeyse tamamı `wrong_result`** — yani model
**çalışan ama yanlış sonuç veren** SQL üretiyor. Sözdizimsel olarak bozuk (`exec_error`,
`no_sql`) ya da read-only ihlali (`invalid_sql`) neredeyse hiç yok. Bu, farklı bir problem
sınıfıdır: SQL gramer olarak doğru, **anlamsal olarak yanlış**. Read-only güvenlik
sözleşmesi de %100 tutmuş — hiçbir model yazma/DDL üretip doğrulayıcıyı geçememiş.

### 5.2 Vaka çalışmaları (gold vs model — nerede patladı)

#### Vaka 1 — Şema yapısı: partition'lı tabloda **çift sayım** (pagila, deepseek-v4-pro)
> *Soru:* "Tüm ödeme tutarlarının toplamı nedir?"

```sql
-- GOLD
SELECT SUM(amount) AS total_amount FROM payment;            -- 67416.51

-- MODEL
SELECT COALESCE(SUM(amount),0) FROM (
  SELECT amount FROM payment
  UNION ALL SELECT amount FROM payment_p2022_01
  UNION ALL SELECT amount FROM payment_p2022_02
  ... ) AS all_payments;                                    -- 134833.02  (2×!)
```
Pagila'da `payment` **partition'lı** bir tablodur; alt partition'lar (`payment_p2022_*`)
zaten ana tablonun parçasıdır. Model bunları **ayrı tablolar sanıp** ana tablo ile birlikte
UNION ALL'layınca her satırı iki kez saydı → cevap tam **2 katı**. Verimlilik tarafında da
ceza var: model `7.9ms · cost 804 · 1.9MB I/O` **vs** gold `4.0ms · cost 402 · 968KB` —
yani hem **yanlış** hem **2× daha ağır**. *Ders: şema yapısı (partitioning) farkındalığı.*

#### Vaka 2 — Çıktı şekli: hesap **doğru**, format **yanlış** (pagila window, mimo-v2.5-pro)
> *Soru:* "En güncel yıl için her ay ve o aya kadarki kümülatif geliri göster."

```sql
-- GOLD: ay = EXTRACT(MONTH ...) → 1,2,3...
SELECT month, SUM(rev) OVER (ORDER BY month) AS running_rev FROM m;

-- MODEL: ay = TO_CHAR(month,'YYYY-MM') → '2022-01','2022-02'...
... SUM(revenue) OVER (ORDER BY month) AS cumulative_revenue ...
```
Kümülatif değerler **birebir aynı** (3094.78, 13259.75, …) — yani **window mantığı doğru**.
Tek fark: model ayı `2022-01` biçiminde döndürdü, gold ise tamsayı `1`. Değer-bazlı kıyas
bunları farklı gördüğü için `wrong_result`. Bu, window özelliğindeki düşük skorun büyük
bölümünü açıklar: **mantık doğru, sunum farklı.** *Ders: çıktı sözleşmesi/format hassasiyeti
(ve değerlendirmenin katılığı).*

#### Vaka 3 — Veri-tipi varsayımı: `'yes'` sanılan flag aslında `1` (northwind, conditional)
> *Soru:* "Ürünlerin yüzde kaçı üretimden kalktı (discontinued)?"

```sql
-- GOLD
... SUM(CASE WHEN Discontinued = 1 THEN 1 ELSE 0 END) / COUNT(*) ...   -- 10.39%

-- MODEL
... SUM(CASE WHEN Discontinued = 'yes' THEN 1 ELSE 0 END) ...          -- 0.0%
```
`Discontinued` sütunu `1/0` (tamsayı) tutar; model bunu **`'yes'/'no'` metni** sandı, hiçbir
satır eşleşmedi → **%0**. *Ders: kolon değer/tip varsayımları; modelin şemayı "tahmin"
etmesi.* Bu üç vaka, hataların üç farklı kaynağını temsil eder: **şema yapısı**, **çıktı
şekli**, **değer/tip varsayımı**.

---

## 6. Verimlilik Analizi (pagila — model SQL ne kadar optimize?)

### 6.1 Önce iki "süre"yi ayıralım
- **Uçtan-uca gecikme (latency):** Kullanıcının soruyu sormasından cevaba kadar geçen
  **toplam** süre — burada **3.8–8.9 saniye**. Bunun neredeyse tamamı **model API çağrısıdır**
  (SQL'i üretmesi); SQL'in veritabanında çalışması bunun yanında ihmal edilebilir.
- **SQL yürütme süresi:** Üretilen sorgunun **veritabanında** çalışma süresi — **milisaniye**
  mertebesinde (~2–3 ms). Verimlilik karşılaştırması bunu kullanır, latency'yi değil.

### 6.2 Mutlak değerler (pagila, case başına medyan)
`EXPLAIN (ANALYZE, BUFFERS)` ile model ve gold SQL ölçüldü. Sayılar **gerçek birimlerle**:

| Model | SQL süresi (model → gold) | Okunan veri / IO (model → gold) | Tepe çalışma belleği (model → gold)* | Uçtan-uca gecikme |
|---|---|---|---|---|
| deepseek-v4-pro | 2.68 → 2.92 ms | 0.95 → 0.95 MB | 243 → 105 KB | 8.9 sn |
| deepseek-v4-flash | 3.35 → 3.10 ms | 0.95 → 0.95 MB | 222 → 105 KB | 4.5 sn |
| mimo-v2.5 | 2.75 → 2.63 ms | 0.95 → 0.95 MB | 105 → 105 KB | 3.8 sn |
| mimo-v2.5-pro | 2.33 → 2.88 ms | 0.95 → 0.95 MB | 226 → 105 KB | 3.8 sn |

\* Tepe çalışma belleği (work_mem): yalnız sıralama/hash adımı bellekte ölçülebilen
case'lerde (~100/150) var; basit sorgularda bu satır boştur.

### 6.3 "0.93×" ne demek?
Bölüm 2'deki **"model/gold süre"** sütunu, case başına **(model SQL süresi ÷ gold SQL süresi)**
oranının medyanıdır:
- **1.0× = gold ile aynı hız**, **<1.0× = gold'dan hızlı**, **>1.0× = gold'dan yavaş**.
- Örnek: mimo-v2.5 **0.93×** → ürettiği SQL, el yazımı gold sorgunun **%93'ü kadar sürede**
  (yani ≈**%7 daha hızlı**) çalışıyor. Küçük olması iyidir. (Mutlak karşılığı: 2.75 ms vs 2.63 ms
  — pratikte ikisi de ~3 ms.)

### 6.4 Çıkarımlar (somut)
- **SQL yürütme süreleri pratikte eşit:** hepsi **~2–3 ms**, gold da ~3 ms. Modellerin ürettiği
  SQL, el yazımı SQL kadar hızlı çalışıyor — yürütmede ölçülebilir bir dezavantaj yok.
- **Okunan veri (buffer/IO) medyanı birebir aynı: 0.95 MB.** Tipik sorguda model ve gold aynı
  miktarda veri tarıyor.
- **Çalışma belleği (work_mem):** medyanda model **~220–240 KB**, gold **105 KB** → model,
  sıralama/hash gereken sorgularda **~2 kat fazla** geçici bellek tutabiliyor (genelde gereksiz
  sıralama/alt-sorgu yüzünden). **mimo-v2.5 burada en iyi** (gold ile aynı, 105 KB).
- **Asıl maliyet SQL değil, model çağrısı:** uçtan-uca 3.8–8.9 sn'nin neredeyse tamamı API'de
  geçiyor. **deepseek-v4-pro 8.9 sn ile ~2 kat yavaş** ve ekstra doğruluk getirmiyor →
  hız/maliyet açısından zayıf; mimo'lar ~3.8 sn ile hem hızlı hem doğru.
- **Kuyrukta patolojik planlar var:** medyan iyi olsa da bazı case'lerde model çok daha ağır
  plan kuruyor. En uç örnek: **mimo-v2.5, `hard_longest_film_per_category`'de gold'un 38 katı**
  plan maliyeti (14515 vs 381) — gereksiz alt-sorgu/çapraz-join kaynaklı. Yani "ortalama iyi
  ama nadiren çok kötü" bir dağılım.
- **Verimlilik ve doğruluk ayrı eksenlerdir:** bir model doğru ama ağır, ya da yanlış ama hafif
  SQL üretebilir; rapor ikisini her case için yan yana gösterir.

---

## 7. Genel Çıkarımlar

1. **Görev zorluğa duyarlı:** Kolay analitik sorularda (sayım, filtre, basit agregasyon) tüm
   modeller güvenilir (%92–100). Ayrım, **çok-join'li / CTE / window / tarih** içeren
   kompozisyonel sorularda (özellikle pagila) ortaya çıkar.
2. **En iyi genel model: mimo-v2.5-pro** — iki kümede de en istikrarlı (northwind 92, pagila
   **81, lider**) ve düşük gecikme (~3.8 sn).
3. **En iyi değer (hız/maliyet): deepseek-v4-flash** northwind'de (%94, ~3.1 sn) — ama pagila'da
   en zayıf (%70). **deepseek-v4-pro** en yavaş (8–9 sn) ve pro olmasına rağmen pagila'da
   mimo-pro'nun gerisinde → ekstra gecikme/maliyet karşılığını vermiyor.
4. **Hatalar sözdizimsel değil anlamsal:** Neredeyse tüm başarısızlık `wrong_result`.
   Modeller çalışan SQL yazıyor ama (a) şema yapısını, (b) çıktı formatını, (c) değer/tipleri
   yanlış varsayabiliyor. Read-only güvenlik sözleşmesi **%100** korundu (hiç `invalid_sql` yok).
5. **Üretilen SQL ideale yakın verimli:** Medyanda gold kadar; ama olguların ~üçte birinde
   model daha ağır plan üretiyor.
6. **window function en zayıf halka** — özellikle pagila'da (%28.6); büyük kısmı doğru-hesap/
   yanlış-format kaynaklı.

---

## 8. Kısıtlar (Limitations)

- **Tek tur (`--repeats 1`):** Modeller determinist değil; tek koşuda bir case geçip diğerinde
  kalabilir. Daha sağlam sayı için `--repeats 3` (çoğunluk oyu) önerilir — bu, Vaka 2 gibi
  "1/3 kaçan" durumları yumuşatır.
- **Değerlendirme katılığı:** Değer-bazlı kıyas, mantığı doğru ama **biçimi farklı** cevapları
  (Vaka 2: ay `1` vs `2022-01`) yanlış sayar. Bu, "yürütme doğruluğu"nun bilinçli, tutarlı
  ama katı bir tanımıdır.
- **Verimlilik yalnız PostgreSQL/pagila'da:** SQLite (northwind) karşılaştırılabilir EXPLAIN
  muhasebesi sunmadığından orada yalnız süre var.
- **Token metriği bu artefaktlarda yok:** Pipeline token tüketimini ölçer ancak rapor CSV'sine
  yazılmamıştır; gerekiyorsa eklenebilir.
- **conditional örneklemi küçük** (3 case): kalıp net ama oran istatistiksel olarak ağır
  yorumlanmamalı.

---

## 9. Ek — Artefakt Envanteri

`benchmark_reports/` (18 dosya):
- `comparison_northwind.md`, `comparison_pagila.md` — modelleri sıralayan karşılaştırma tabloları.
- `<model>_<dataset>.md` (8 adet) — **kanıt raporu**: her başarısız case için soru + gold SQL +
  gold sonuç vs model SQL + model sonuç + verimlilik; başarılılardan örnekler.
- `<model>_<dataset>.csv` (8 adet) — **150 case'in tamamı**, case başına: pass/fail, outcome,
  reason, latency, model/gold yürütme süresi, plan maliyeti, buffer, tepe bellek, satır sayıları.

Üreten araç: `sql-assistant-benchmark-report` (çoklu-model, dosya tabanlı rapor).
Yöntem detayı: [text2sql_evaluation.md](text2sql_evaluation.md).

---

*Bu rapor 4 model × 2 dataset × 150 case (tek tur) koşusunun artefaktlarından üretilmiştir.
Sayılar `benchmark_reports/*.csv` dosyalarından, vaka örnekleri `*.md` kanıt raporlarından
türetilmiştir.*
