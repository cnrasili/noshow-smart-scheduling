# Proje Sunum Rehberi

> Rehber 15 Aralık 2026 tarihinde güncellendi. Danışman senaryoyu 6 Aralık'ta değerlendirdi. Sunumdan önce sonuç tablosunu ve canlı arayüzü yeniden kontrol edin.

## Bu dosya nasıl çalışılır?

Önce 30 saniyelik anlatımı, sonra proje akışını ve sonuçları çalışın. Jüri soruları bölümünü sesli prova edin. Kaynak dosyalara bağlantılar ekledim.

- **Uygulandı:** Kodda veya teknik belgede karşılığı var.
- **Ölçüldü:** Veriden ya da tekrarlı hesaplardan elde edildi.
- **Varsayım:** Simülasyon için seçildi; klinik ölçümü veya Türkiye standardı değil.
- **Kısmen uygulandı:** Mekanizma var; gerçek kullanım/doğrulama eksik.
- **Açık:** Danışman kararı veya doğrulama gerekiyor.
- **Bu çalışmada yeniden doğrulanmadı:** Canlı uygulama veya güncel GitHub durumu ayrıca kontrol edilmedi.

Ana kaynaklar: [README](../README.md), [model özellikleri](features.md), [karar listesi](decision-list.md), [model karşılaştırması](model-comparison.md), [simülasyon sonuçları](results-summary.md), [bekleme dağılımı](waiting-time-distribution.md), [simülasyon doğrulaması](simulation-validation.md).

---

## 1. Projeyi tek cümlede anlat

**Proje, hastanın randevusuna gelmeme olasılığını geçmiş randevu ve hasta bilgilerinden tahmin ediyor; boş kalma riski yüksek saatlere sınırlı sayıda ek hasta almayı deniyor ve bunun bekleme, boş oda ve mesai aşımı sonuçlarını simülasyonda karşılaştırıyor.**

Bu, “herkesi daha hızlı muayene eden” veya “kimin gelmeyeceğini bilen” sistem değildir. Olasılık tahmini yapar. Sonuçlar veri ve simülasyon varsayımlarına bağlıdır.

### 30 saniyelik sunum metni

> “Polikliniklerde randevusuna gelmeyen hastalar kapasitenin boş kalmasına yol açabiliyor. Her saate gelişigüzel fazla hasta yazmak ise bekleme ve mesai aşımı riskini artırabiliyor. Biz, randevu anında bilinen hasta bilgileriyle gelmeme olasılığını tahmin ediyor, yüksek riskli dolu saatlere kontrollü ek randevu kuralı uyguluyoruz. Modeli gerçek bir randevu veri kümesinde zaman sıralı ayırmayla değerlendirdik. Ardından sabit planla risk tabanlı planı aynı rastgele koşullarda SimPy ile karşılaştırdık. Simülasyonda daha fazla hasta görüldü ve oda boşluğu azaldı; bekleme de bir miktar arttı. Sonucu bu nedenle kazanç-maliyet dengesi olarak yorumluyoruz. Sayılar Türkiye’de ölçülmüş klinik performansı değil, açıkça belirtilen varsayımlar altındaki deney sonucudur.”

### Ana anlatı

1. **Tahmin:** Bu randevuya gelmeme olasılığı nedir?
2. **Karar:** Dolu slot kontrollü olarak bir ek hastayı alabilir mi?
3. **Değerlendirme:** Ek hasta almak bekleme, oda boşluğu ve mesai aşımını nasıl değiştirir?
4. **Sınırlama:** Veri Brezilya’dan; saat, talep, gecikme ve muayene süresi varsayımsal. Danışman senaryoya yüz geçerliği verdi; yerel ölçümle istatistiksel doğrulama yapılmadı.

---

## 2. Sorun ve proje kapsamı

Gelmeyen hasta, o saate ayrılmış oda ve personel zamanını boş bırakabilir. Her slota fazla kişi yazmak ise herkes geldiğinde kuyruk oluşturabilir. Projenin sorusu:

> **Gelmemesi daha olası hastaların randevu saatlerinde sınırlı ek randevu politikası, kapasite kullanımını iyileştirirken beklemeyi kabul edilebilir düzeyde tutabilir mi?**

Karşılaştırılan yaklaşımlar:

- **Sabit plan:** Slot başına bir hasta. Bekleme düşük olabilir; gelmeyen olduğunda kapasite boş kalır.
- **Kontrolsüz fazla randevu:** Boşluğu azaltabilir; herkes gelirse bekleme ve mesai aşımı artabilir.
- **Proje kuralı:** Ek kişiyi ancak risk ve slot kapasitesi izin verirse kabul et.

Tek bir KPI’ı en iyi yapmak yeterli değildir. Daha fazla hasta görmek, azalan boş zaman, bekleme ve mesai aşımı birlikte değerlendirilir.

### Sistemde bulunanlar

- Hasta ve birim çalışanı için randevu web uygulaması.
- No-show tahmin modeli ve modeli çalıştıran API.
- Risk eşiğiyle kontrollü randevu kuralı.
- Ortak PostgreSQL veritabanı.
- SimPy ile karşılaştırmalı, olay tabanlı klinik oturumu.
- Yönetim ekranında KPI, karar, demo SMS ve A/B özeti.
- Docker Compose ile servisleri birlikte çalıştırma düzeni.

### Gerçek saha sisteminde olmayanlar

- Hastane bilgi sistemi entegrasyonu.
- Türk hastalardan toplanmış ve yerel olarak doğrulanmış model verisi.
- Gerçek telefon numarası/SMS sağlayıcısına mesaj gönderimi.
- Ölçülmüş muayene başlama-bitiş saatlerine dayalı canlı KPI.
- Teşhis, aciliyet veya klinik triyaj.
- Danışman yüz geçerliği onayı.

Sunumda sistemi “üretim hastane sistemi” veya “Türkiye’de etkinliği kanıtlandı” diye tanımlamayın. Bu, prototip ve varsayımları açık araştırma çalışmasıdır.

---

## 3. Sistem parçaları ve aralarındaki ilişki

```mermaid
flowchart LR
    P[Hasta / birim çalışanı] --> FE[Web arayüzü<br/>React]
    FE --> WB[Web backend<br/>FastAPI]
    WB --> DB[(Ortak PostgreSQL)]
    WB --> OS[Overbooking servisi<br/>FastAPI]
    OS --> DB
    ADM[Yönetim ekranı<br/>iç ağ] --> OS
    ADM --> DB
    M[ML eğitim ve dışa aktarma] -->|model dosyası| OS
    M -->|risk ve sonuç verisi| SIM[SimPy simülasyonu]
    DB --> SIM
```

| Parça | Basit açıklama | Teknoloji / dizin |
|---|---|---|
| Web frontend | Hasta ve çalışanların gördüğü sayfalar | React, TypeScript, Vite; web/frontend |
| Web backend | Giriş, randevu, iptal, slot ve katılım işlemleri | FastAPI; web/backend |
| Overbooking servisi | Tahmin, ek randevu kararı, mesaj zamanı, A/B ve KPI API’leri | FastAPI; overbooking-service |
| Yönetim servisi | Yönetici girişi, KPI ve kayıt ekranları | FastAPI/Jinja; admin-service |
| Veritabanı | Servislerin sahip oldukları tabloları yazıp okuduğu ortak yer | PostgreSQL, SQLAlchemy, Alembic; db |
| ML hattı | Veriyi temizler, modelleri karşılaştırır ve modeli dışa aktarır | pandas, scikit-learn; ml |
| Simülasyon | Aynı hasta ve rastgele koşullarda kuralları karşılaştırır | SimPy; simulation |

Arayüz doğrudan overbooking servisine bağlanmaz; web backend üzerinden çalışır. Servisler ortak veritabanı kullanır, ancak farklı sorumlulukları vardır.

Proje iş modeli **Aile Hekimliği / General Practice** adlı tek birimdir. Doktor adı veya doktor ataması modellenmez. Veritabanında doctors gibi eski tablo/alan adları bulunabilir; bundan “projede doktor ataması var” sonucu çıkarılmamalı. Simülasyon kapasitesi birim/klinik oturumu düzeyindedir.

Daha fazla: [API sözleşmesi](api-contract.md).

---

## 4. Veri kaynağı ve temizleme

Model ve deneyler, açık **Medical Appointment No Shows** veri kümesini kullanır. Veri 2016’da Brezilya’nın Vitória kentindeki kamu kliniklerinden gelir. Türkiye’deki aile sağlığı merkezi verisi değildir.

| Veri özeti | Değer |
|---|---:|
| Ham randevu satırı | 110.527 |
| Temizleme kurallarıyla dışarıda bırakılan | 6 |
| Temiz randevu satırı | 110.521 |
| Tekil hasta | 62.298 |
| No-show oranı | Yaklaşık %20,19 |
| Tarih aralığı | 29 Nisan–8 Haziran 2016 |

Kaynak verinin lisansı **CC BY-NC-SA 4.0**’tır. Kaynak kodun MIT lisansı farklıdır; veri lisansı ayrıca geçerlidir.

Veri kümesi randevu tarihini içerir, gün içindeki randevu saatini içermez. 08.00, 08.15 gibi simülasyon saatleri gerçek hasta saatleri değil; deney için oluşturulmuş sentetik saatlerdir.

Temizleme adımında alan adları standartlaştırılır, tarihler çözümlenir, randevuya kalan gün ve hafta günü hesaplanır. Randevu günü rezervasyon gününden önce olan 5 satır ve yaşı −1 olan 1 satır dışarıda bırakılır. Temiz veriye raporlama için General Practice birimi ve yaş grubu eklenebilir; bunlar model özellikleri değildir.

No-show etiketinde 1 hastanın gelmediğini, 0 geldiğini gösterir.

Daha fazla: [README — Dataset](../README.md#dataset), [tekrar üretim rehberi](reproduction.md), [temizleme kodu](../ml/data/clean_data.py).

---

## 5. Model neyi kullanıyor?

Model, **randevu alındığı anda bilinen** 11 özelliği kullanır:

1. `lead_days`: randevuya kaç gün kaldığı.
2. `weekday`: randevunun haftanın günü.
3. `age`: yaş.
4. `gender_male`: cinsiyet kodu.
5. `scholarship`: veri kümesindeki program/yardım alanı.
6. `hipertension`: hipertansiyon kaydı.
7. `diabetes`: diyabet kaydı.
8. `alcoholism`: alkolizm kaydı.
9. `handcap`: veri kümesindeki engellilik alanı.
10. `prior_appt_count`: rezervasyon öncesindeki randevu sayısı.
11. `prior_noshow_count`: rezervasyon öncesindeki gelmeme sayısı.

Hasta geçmişi, sadece randevu rezervasyonundan önce bilinen kayıtları sayar.

### SMS_received neden kullanılmıyor?

Hatırlatma SMS’i randevu alındıktan sonra gönderilebilir. Tahmin anında bilinmeyen özelliği modele vermek, model geleceği görmüş gibi sonuç üretir. Bu **veri sızıntısıdır**. Bu nedenle `SMS_received` özellik değildir. Hasta kimliği ve Neighbourhood de özellik olarak kullanılmaz.

Özellik sözleşmesi: [features.md](features.md).

---

## 6. Model nasıl eğitilip değerlendirildi?

Karşılaştırılan adaylar lojistik regresyon, Random Forest, karar ağacı ve basit referans tahminleridir. Tarih sırası korunmuştur:

- Eğitim dönemi: 29 Nisan–1 Haziran 2016, 88.535 randevu.
- Test dönemi: sonraki tarihler, 21.986 randevu.
- No-show oranı eğitimde %20,6, testte %18,5.
- Hiperparametre seçimi eğitim dönemindeki genişleyen zaman pencereli bloklarla yapıldı.
- Ölçekleme eğitim verisinden öğrenildi.
- Test kümesi model veya eşik seçmek için kullanılmadı.

| Model | Test ROC-AUC | Brier | Log-loss |
|---|---:|---:|---:|
| Random Forest, seçilen | 0,729 | 0,136 | 0,423 |
| Karar ağacı | 0,720 | 0,138 | 0,426 |
| Lojistik regresyon | 0,658 | 0,145 | 0,461 |
| R4 referans kuralı | 0,577 | 0,150 | 0,475 |
| Sabit oran | 0,500 | 0,151 | 0,480 |

Random Forest bu karşılaştırmada en yüksek ROC-AUC ve en düşük log-loss değerini verdi. Model `random_forest-v1` olarak overbooking servisine teslim edildi.

### AUC’yi doğru açıklayın

**AUC 0,729, yüzde 72,9 doğruluk demek değildir.** Modelin no-show olan hastayı show-up olandan daha yüksek riskte sıralama başarısıdır. 0,5 rastgele sıralamaya, 1,0 kusursuz sıralamaya karşılık gelir.

“Yüzde kaç doğru biliyor?” sorusuna:

> “Buradaki 0,729 doğruluk oranı değil; sıralama metriği. Doğruluk için sınıf eşiği ve sınıf dengesini ayrıca belirlemek gerekir.”

### %30 eşiği ve %22 F1 eşiği neden farklı?

Random Forest’ın eğitim dışı tahminlerinde F1’i en yüksek yapan eşik yaklaşık **0,22**. Canlı overbooking kuralındaki **0,30** ise ekipçe seçilmiş işletim eşiği. Bunlar farklı amaçlar için kullanılan değerlerdir.

Test kümesinde no-show eşiği 0,30 olduğunda precision 0,331, recall 0,476, F1 0,390; yüksek riskli işaretlenenlerin oranı %26,6’dır. Başka deyişle, bu eşikle işaretlenenlerin yaklaşık üçte biri testte gelmedi; gerçek no-show vakalarının yaklaşık %47,6’sı işaretlendi. Bu bir olasılık tahminidir, kesin hüküm değildir.

Ayrıntılar: [model-comparison.md](model-comparison.md), [eğitim kodu](../ml/evaluate_models.py).

---

## 7. Web uygulamasında randevu akışı

Aşağıdaki akış kaynak koduna ve API sözleşmesine göredir. Simülasyondaki 15 dakika geç kalma kuralını canlı web uygulamasına aitmiş gibi anlatmayın.

```mermaid
sequenceDiagram
    actor Hasta
    participant FE as Web arayüzü
    participant WB as Web backend
    participant OS as Overbooking servisi
    participant DB as PostgreSQL
    Hasta->>FE: Gün ve saat seçer
    FE->>WB: Randevu isteği
    WB->>WB: Geçmiş tarih, günlük tekrar, kapasite kontrolleri
    WB->>OS: Slot için karar isteği
    OS->>DB: Hasta geçmişi ve slot bilgisi
    OS->>OS: Özellikleri hesapla, risk tahmin et, kural uygula
    OS-->>WB: İzin/ret ve gerekçe
    WB->>DB: İzin varsa randevuyu kaydet
    WB-->>Hasta: Sonucu göster
    WB-)OS: Kayıt veya iptal olayı
    OS->>DB: Karar ve demo mesaj kayıtları
```

1. Hasta arayüzden gün ve saat seçer.
2. Backend geçmiş tarihleri, aynı hastanın aynı slotta tekrarını, aynı gün ikinci randevuyu ve slot kapasitesini kontrol eder.
3. Aynı anda iki kişinin son kapasiteyi almaya çalışmasını önlemek için veritabanı kilitleri kullanılır.
4. Backend, gerekirse overbooking servisine danışır.
5. Servis hastanın özelliklerini/geçmişini okur, no-show riski üretir ve slot kuralını uygular.
6. İzin verilirse backend randevuyu kaydeder. Ardından olay servise iletilir.
7. İptalde randevu silinir ve henüz gönderilmemiş demo mesajlar iptal edilir.

Bir hasta aynı birimde aynı klinik gününde ikinci randevuyu alamaz. “Gelmedi” işareti randevu saatinden önce verilemez. Bunlar web randevu uygulamasının kurallarıdır; IEN simülasyon kuralından ayrıdır.

Overbooking servisi yanıt veremezse backend en fazla 3 saniye bekler. Servis yokken boş slot randevusu devam edebilir; dolu slota ek hasta verilmez.

Kaynak: [web backend randevu akışı](../web/backend/web_backend/appointments.py), [API sözleşmesi](api-contract.md).

---

## 8. Overbooking kuralı

**Overbooking**, bir slota kapasitesinden fazla randevu eklemektir. Normal slot kapasitesi 1, varsayılan üst sınır 2 kişidir; yani slot başına en fazla bir ek hasta.

Canlı eşik kuralı:

1. Slot boşsa normal randevu verilebilir.
2. Slot üst kapasitesine ulaşmışsa yeni randevu reddedilir.
3. Öğle arasından ve kapanıştan önceki son 3 slota ek randevu verilmez; boşlarsa normal randevuya açıktırlar (15 Aralık 2026 kararı; dört saatlik deneyler de uygular, etkileşimli ekrana #101 ile eklenecek).
4. Diğer slotlar doluysa, hâlihazırda rezerve edilmiş kişilerin no-show riskleri değerlendirilir. Hepsi eşiğe eşit veya üzerindeyse ek randevu mümkün olabilir.
5. Günlük ek randevu sınırı yoktur; sınırı slot kapasitesi belirler (14 Aralık 2026 kararı).
6. Karar, gerekçe, eşik ve model sürümü kaydedilir.

Örnek: Eşik %30. Dolu slotta bulunan hastalardan birinin riski %18 ise slot ek hastayı alamaz. Mevcut hastaların hepsi %30 veya üzerindeyse, slot kapasitesi de uygunsa ek randevu kabul edilebilir.

**Teknik nüans:** Servis yeni aday için de risk tahmini hesaplayıp kayda alır. Ancak slotun ek kişiye uygunluğu, mevcut rezervasyonların risk koşuluyla belirlenir. “Adayın riski %30’u geçtiği için tek başına overbook ediliyor” diye anlatmayın.

### Eşikleri birbirine karıştırmayın

| Senaryo | Plan | Talep | Günlük ek randevu sınırı |
|---|---:|---:|---:|
| Ana IEN analitik sonuçları | 20 × 12 dk | 25 | Yok |
| Etkileşimli tam gün varsayılanı | 40 × 12 dk | 50 | Yok |
| Etkileşimli şablon 2 ve 3 | 40 × 12 dk | 50 | Yok |
| Web demo seed takvimi | README’de 08.00–12.00, 20 × 12 dk | Kullanım sırasında değişir | Yok (servis kuralı) |

Ana araştırma sonucu **20 slotluk dört saatlik** analitik oturuma aittir. Etkileşimli tam gün varsayılanı ile şablon 2 ve 3, 40 slot × 12 dakika kullanır. Hiçbirinde günlük ek randevu sınırı yoktur (14 Aralık 2026 kararı). Son 3 slot kuralı dört saatlik oturumda ve serviste uygulanır; etkileşimli ekranda henüz yoktur (#101). Aynı çalışma değillerdir.

Kaynak: [kural kodu](../overbooking-service/overbooking_service/rules.py), [servis ayarları](../overbooking-service/config.yaml), [karar listesi](decision-list.md).

---

## 9. Simülasyon nasıl çalışıyor?

SimPy bir klinik oturumunu olay olay ilerletir: randevu saati, geliş, muayene başlangıcı/bitişi, bekleme ve oturum sonu. Farklı politikalar aynı talepleri, gelme sonuçlarını, geliş sapmalarını ve muayene sürelerini görür. Bu yönteme **common random numbers** denir; politika farkını daha adil eşleştirir.

### Ana analitik koşu: dört saat

- 20 slot × 12 dakika = 240 planlı dakika.
- 25 randevu isteği; kapasite 20’den 5 fazla.
- Risk eşiği %30.
- Günlük ek randevu sınırı yok.
- Slot başına en fazla 2 hasta.
- Son 3 slota ek randevu verilmez.

### Ekrandaki interaktif simülasyon: tam gün

Ekran 08.00–17.00 arasındadır. Danışmanla kararlaştırılan öğle arası 12.00–13.00'tür. Böylece 8 açık saat, 40 adet 12 dakikalık slot, 20 sabah ve 20 öğleden sonra slotu bulunur. İlk öğleden sonra slotu 13.00'tür. Varsayılan talep 50’dir; günlük overbook sınırı yoktur.

Geçmiş veri gün içi saat içermediğinden slot saatleri sentetiktir. Bu saatler yalnızca simülasyon planında kullanılır.

Ekran geçmiş randevu kayıtlarını 50 istekli oturumlara bölebilir. Bu, klinik gerçekten günde 50 yeni talep aldı anlamına gelmez. Bu, senaryo girdisidir.

### Sentetik saatlerin DB’ye yazılması

Sadece açıkça kaydedilen simülasyon planı sentetik saatleri `simulation_runs` ve `simulation_appointment_assignments` tablolarında saklar. Tarihsel randevu tarihini, ML özelliğini veya simülasyon dışı hesabı değiştirmez. Sıradan interaktif çalışma kayıtlı plan oluşturmaz.

### Geliş ve hizmet süresi varsayımları

- Veri tabanlı koşuda risk ve gerçek show/no-show sonucu, modelin görmediği geçmiş kayıtların tahmin ve sonucundan örneklenir.
- Empirik risk yoksa Beta(2,8) dağılımı kullanılabilir; ortalama risk %20’dir.
- Geliş sapması: ortalaması 0, standart sapması 4 dakika olan normal dağılım.
- Randevu saatinden erken muayene başlatılmaz.
- Muayene: log-normal dağılım; 10 dakika parametre ortalaması; CV 0,43; değerler 3–15 dakika arasında sınırlandırılır (bir muayene en fazla 15 dakika; 14 Aralık 2026 kararı).
- 7,5–12,5 dakika tipik aralıktır; sert sınır değildir.
- Ortalama bekleme hedefi 15 dakikanın altıdır. Tek hasta 15 dakikadan uzun bekleyebilir; 60 dakikayı aşması ölçüt ihlalidir.
- Hekim 12.00’de muayenedeyse hastayı bölmeden bitirir; 12.00’de bekleyen hastaları da görür, sonra molaya çıkar ve 13.00’te döner (#101, danışmanın 9 Aralık cevabı). 12.00’den sonra hazır olan hasta 13.00’ü bekler. 12.00’den sonra muayeneye harcanan süre boş zaman veya öğle arası sayılmaz.

Bu sayılar yerel klinikte ölçülmüş değildir. Log-normal seçim pozitif süreli ve sağ kuyruğa izin veren bir senaryo seçimidir; mevcut belgeler bir Türk kliniğine istatistiksel fit yapıldığını söylemiyor.

### Parametre kaynaklarının sınırı

- Önceki 15 dakikalık slot senaryosu için KPI belgesi beş ABD birimindeki bir birinci basamak çalışmasını örnek verir. Güncel analitik senaryo 20 slot × 12 dakika, tam gün ekranı 40 slot × 12 dakikadır. Bunlar Türkiye geneli standardı değildir.
- Güncel muayene süresi parametresi 10 dakikadır. KPI belgesindeki 2008 Türkiye aile hekimliği araştırması 10,7 dakika ortalama, 4,64 dakika standart sapma ve 3–30 dakika aralık bildirir; düşük yanıt oranı ve farklı dönem/ortam nedeniyle yerel kliniğe istatistiksel uyumu kanıtlamaz.
- 0 ortalama ve 4 dakika standart sapmalı normal geliş sapması basitleştirmedir; yerel geliş saati verisi yoktur. KPI belgesindeki İtalya çalışması gelişlerin normal dağılmadığını bildirir; bu çalışma seçilen normal dağılımı kanıtlamaz.
- Güncel analitik koşul 25 istek/20 slot; tam gün varsayılanı 50 istek/40 slot. Ortalama bekleme hedefi <15 dakika, tekil bekleme üst sınırı ≤60 dakikadır. Bunlar yerel talep ölçümü veya evrensel bekleme standardı değildir.

Ayrıntılı kaynak ve sınırlama notları: [KPI tanımları](kpi-definitions.md) ve [ekip karar listesi](decision-list.md).

### 08.00 randevusuna 08.05’te gelen hasta

08.00 slotunun hakkı 08.15’e kadar korunur:

- 08.05’te gelirse, devam eden muayene bitince bekleyen sıraya katılır.
- 08.15 tam sınırdır ve kabul edilir.
- 08.15:01’den sonra gelirse reddedilir.
- Sonraki slot saatleri bu gecikme nedeniyle ötelenmez.

### Öncelikli hasta

Öncelik bekleyenler arasında rank numarasıyla sıralanır; küçük numara daha yüksek önceliktir. **Hayatı tehdit eden acil vaka** açıkça işaretlendiyse devam eden muayeneyi keser. Acil vaka bittikten sonra bölünen hasta kalan muayene süresine devam eder ve olağan bekleyen hastalardan önce yeniden alınır. Başka bir hayatı tehdit eden acil vaka gelirse bu devam eden hizmeti yeniden bölebilir. Rank 1 etiketi tek başına muayeneyi bölmez. Bekleme KPI'ı ilk muayene başlangıcına kadar ölçülür; kesinti süresi bu ortalamaya eklenmez. Kaggle'da acil vaka kaydı yoktur. Tek günlük ekran demosu, `simulation/data/synthetic_emergency_events.csv` dosyasındaki 6 Haziran 2016 08.16 sentetik kaydını kullanır; tüm günler KPI koşusuna katılmaz.

| Rank | Ekipçe verilen grup adı |
|---:|---|
| 1 | Acil vakalar |
| 2 | Engelli hastalar |
| 3 | Hamileler |
| 4 | 65 yaş ve üzeri |
| 5 | 7 yaşından küçük çocuklar |
| 6 | Şehit yakınları, malûl ve gaziler ile aileleri |
| 7 | Askeri personel, emeklileri ve bakmakla yükümlü oldukları kişiler |
| 8 | Koruma kararı bulunan çocuklar |
| 9 | Şiddet mağduru kadınlar ve çocuklar |
| 10 | Görevdeki hâkimler ve Cumhuriyet savcıları |
| 11 | Diğer hastalar; standart sıra |

Bu tablo ekip girdisinin simülasyondaki açıklamasıdır. Güncel mevzuatın veya kurum politikasının hukuki onayı diye sunulamaz.

### Doğrulama neyi kanıtlıyor?

Küçük, elle hesaplanabilir senaryolar mekanik ve aritmetik kontrollerdir:

- 15 dakikalık slota tek hasta, 5 dakika muayene: 0 bekleme, 10 boş dakika, 0 mesai aşımı, 1/3 kullanım.
- Risk 0, 16 slot ve 20 istek: 16 planlı, 4 ertelenmiş, overbook yok.
- Eşik 0 ve günlük limit 4: 20 planlı, 4 overbook slot.
- 08.15 geliş kabul; 08.15:01 geliş reddedilir.
- Hayatı tehdit eden vaka, 2. dakikada devam eden 10 dakikalık muayeneyi böler; 3 dakikalık acil işlemden sonra önceki muayene 13. dakikada tamamlanır. Sıradan rank 1 hastası ise yalnızca bekleyenler arasında öne geçer.

Bunlar simülasyon kodunun beklenen kuralları uyguladığını doğrular; belirli bir kliniği temsil ettiğini tek başına kanıtlamaz. Danışman yüz geçerliği geri bildirimi 6 Aralık 2026'da alındı; yerel ölçümle istatistiksel doğrulama değildir.

Kaynak: [simulation-validation.md](simulation-validation.md), [simülasyon çekirdeği](../simulation/clinic_sim.py), [interaktif uygulama](../simulation/app.py), [arayüz](../simulation/ui/app.html).

---

## 10. Sonuçları doğru yorumlama

Ana sonuç, **20 slot × 12 dakika ve 25 istekli dört saatlik analitik senaryodur**. Sayılar oturum başına ortalamadır; saha ölçümü değildir.

| Ölçü | Kural yok | %30 eşik, günlük sınır yok, son 3 slota ek yok | Fark |
|---|---:|---:|---:|
| Görülen hasta | 16,00 | 19,25 | +3,25; yaklaşık +%20 |
| Ortalama bekleme | 1,04 dk | 3,91 dk | +2,87 dk |
| Oda boş zamanı | 88,58 dk | 58,37 dk | −30,21 dk |
| Mesai aşımı | 1,52 dk | 2,26 dk | +0,74 dk |
| Kullanım oranı | 0,64 | 0,77 | +0,13 |
| Geç geliş nedeniyle reddedilen | 0,002 | 0,003 | +0,001 |

Bekleme **azalmadı**; 1,04 dakikadan 3,91 dakikaya çıktı. Bunun yanında görülen hasta sayısı arttı ve boş zaman azaldı. Sonuç kazanç ve bedellerin birlikte değerlendirilmesidir.

### Ortalama tüm hastaları anlatmaz

3000 eşli dört saatlik oturumluk bekleme dağılımında seçilen kural için:

- Medyan: 0,66 dakika.
- 90. yüzdelik: 12,91 dakika.
- 95. yüzdelik: 16,90 dakika.
- 99. yüzdelik: 25,63 dakika.
- 15 dakikadan uzun bekleyen hasta: %6,86.
- 60 dakikadan uzun bekleyen hasta: yok (%0,00); en uzun gözlenen bekleme 45,70 dakika.
- Hiçbir oturumda 60 dakika sınırı aşılmadı.

Ortalama bekleme 4,14 dakika ile 15 dakikanın altındadır ve bu 3000 oturumda hiçbir hasta 60 dakikayı aşmadı. 2000 oturumluk ana deneyde ise 38.497 hastadan biri 60,4 dakika bekledi. Bu sonuçlar dört saatlik analitik senaryoya aittir; tam gün ekranı en uzun bireysel beklemeyi ayrıca gösterir. 15 dakikayı aşan beklemeler overbook edilmiş slotlardaki hastalarda daha sıktır (%9,98; diğer hastalarda %5,49).

### Ek bir hasta başına bekleme maliyeti

3000 oturumluk ayrı bekleme-maliyet analizinde kural oturum başına 3,28 ek hasta görür. Toplam hasta beklemesi yaklaşık 62,9 hasta-dakika artar; ek görülen hasta başına yaklaşık 19,2 toplam bekleme dakikasıdır. Mesai aşımı farkı yaklaşık 0,84 dakikadır.

**Hasta-dakika**, farklı hastaların beklemelerinin toplamıdır. İki hasta 5’er dakika beklediyse toplam 10 hasta-dakika eder.

### Sayıları karıştırmayın

- Ana politika karşılaştırması 2000 oturum; bekleme dağılımı 3000 oturumdur. Ufak sayı farkları beklenebilir.
- 20/25 dört saatlik ana deney, 40/50 tam gün varsayılan arayüz koşusuyla aynı değildir. Şablon 2 ve 3 de 40 slot × 12 dakika kullanır.
- Sonuçlar risk havuzu, 12 dakika slot, 10 dakika muayene parametresi, 3–15 sınırı, gecikme dağılımı ve talep varsayımına bağlıdır.
- 7,5 dakika muayene süresi varsayımında bekleme farkı +1,11 dakika; 12,5 dakikada +6,14 dakika olmuştur.
- Bu sayılar belirli bir klinik veya Türkiye geneli için tahmin değildir.
Kaynaklar: [results-summary.md](results-summary.md), [experiment-results.md](experiment-results.md), [waiting-time-distribution.md](waiting-time-distribution.md).

---

## 11. Mesaj ve A/B deneyi

Overbooking servisi randevu için onay ve varsayılan olarak 24 saat önce hatırlatma mesajı kaydı oluşturabilir. Zamanlanmış görev mesajı işler. Randevu iptal edilirse gönderilmemiş mesaj da iptal edilir. Aynı randevu ve mesaj türü için tekrar engellenir.

**Gerçek SMS gönderilmiyor.** Telefon numarası veya SMS sağlayıcısı yok. Demo mesajı DB/loga yazılır ve yönetim ekranındaki SMS kutusunda gösterilir. Hasta numarasından türetilen teknik e-posta alanı şema gereği tutulabilir; iletişim için kullanılmaz.

Hasta, kimliği ve sabit salt ile reminder ya da control grubuna atanır. Aynı hasta sonraki randevularda aynı grupta kalır.

- Her iki grup onay mesajı alır.
- Yalnızca reminder grubuna hatırlatma verilir.
- Geldi/gelmedi sonuçları karşılaştırılır; iki oran z-testiyle özetlenebilir.
- Hasta başına analizde sonucu olan ilk randevu sayılır; aynı hasta bağımsız gözlem gibi tekrar sayılmaz.

Bu altyapı, SMS’in gelmeme oranını düşürdüğünü kanıtlamaz. Kaggle’daki `SMS_received` randomize deney değildir. Simülasyondaki %10–30 hatırlatma etkileri varsayımsal senaryolardır. Gerçek etki ancak etik ve kurumsal onaylı bir A/B çalışmasıyla ölçülebilir.

Kaynak: [overbooking-service README](../overbooking-service/README.md), [varsayımsal hatırlatma deneyi](experiment-results.md#5-reminder-scenario-hypothetical-600-sessions).

---

## 12. KPI ve yönetim ekranı

| KPI | Basit tanım |
|---|---|
| Bekleme | Muayene başlangıcı − geliş saati ile randevu saatinden geç olanı |
| Boş zaman | Planlı oturumda odanın hastasız kaldığı süre |
| Mesai aşımı | Odanın plan sonundan sonra çalıştığı süre |
| Kullanım | Muayene süresi / planlı oturum süresi |
| Overbook slot | Birden fazla randevu verilmiş slot |

Yönetim ekranındaki KPI **gerçek başlangıç/bitiş sensör ölçümü değildir**. Web uygulaması muayenenin gerçek başlangıç ve bitiş saatini saklamaz. `GET /kpi` günü modelleyerek tekrar oynatır: `attended=true` işaretlileri slot sırasına koyar, varsayılan 10 dakika hizmet verir ve zamanında geldiklerini varsayar. Katılımı işaretlenmemişler görülen sayılmaz.

Jüriye:

> “Bu ekran uygulamadaki katılım kayıtlarını ve varsayılan hizmet süresini kullanarak günü yeniden oluşturan KPI özetidir; gerçek bekleme saatini sensörle ölçmez.”

Kaynak: [KPI tanımları](kpi-definitions.md), [admin README](../admin-service/README.md).

---

## 13. Gizlilik ve güvenlik

- Hastalar açık verideki `PatientId` ile tanımlanır; T.C. kimlik numarası kullanılmaz.
- Hasta numarasıyla giriş, kamuya açık veri setinin demo akışıdır; gerçek hastane kimlik tasarımı olarak görülmemeli.
- Parolalar hash’lenir; oturum, hız sınırlama ve CSRF korumaları gibi mekanizmalar var.
- Yönetim servisi ayrıdır ve iç ağ için tasarlanmıştır. DB ve iç servisler dış dünyaya açık değildir.
- Gerçek hastaneye geçişte kurumsal VPN/ağ, HTTPS, MFA, yetkilendirme, veri koruma incelemesi ve entegrasyon gerekir.
- Hasta risk puanı hasta ekranında gösterilmez. Tanı/ceza veya hekim kararının yerine geçmez.
- Model yaş, cinsiyet ve sağlık göstergeleri kullanır. Gerçek kullanım öncesi alt grup performansı ve adalet etkisi ayrıca incelenmelidir. Yeni/geçmiş randevulu alt grup raporu tam adalet denetimi değildir.

---

## 14. Jüri demosu için 5–7 dakikalık akış

Ortam hazırlanmış ve çalışıyor ise:

1. **Problemi anlat:** No-show kapasiteyi boş bırakabilir; gelişigüzel fazla randevu kuyruk yaratabilir.
2. **Web akışını göster:** Hasta ve birim çalışanının farklı görevlerini açıkla.
3. **Karar akışını anlat:** Boş slot ile dolu slot farkını ve slot kapasitesini göster; günlük sınır olmadığını ve son 3 slota ek randevu verilmediğini belirt.
4. **Model raporunu aç:** AUC’nin accuracy olmadığını ve testin tarih sıralı olduğunu söyle.
5. **Simülasyon ekranını aç:** “Kural yok” ve eşik kuralını aynı koşulda karşılaştır. Varsayılan tam gün ile şablon 2 ve 3, 40/50 ve 12 dakikalık slotlar kullanır. Öğle aralığı 12.00–13.00’tür; aktif muayene ve 12.00’de bekleyen hastalar tamamlanınca hekim molaya çıkar ve 13.00’te döner. “Yeni rastgele örnek” ile farklı bir hasta akışı göster. Beklemeyi hızlıca görmek için “Sonraki beklemeyi göster” düğmesini kullan; muayene alanı ve bekleme kuyruğundaki hastaya ya da çizelgedeki hasta numarasına tıklayarak gözlenen sonucu ve bütün gelmeme olasılığı tahminlerini aç. Acil olay düğme veya simülasyon ayarı değildir: 6 Haziran 2016'yı seç; ekrandaki sentetik veri kaydı 08.16'da 5 dakikalık vakayı başlatır. Bir dakikalık adımlarla veya yavaş oynatmayla muayene kesintisini ve devamını göster. Bu tekil kayıt tüm günler KPI koşusuna girmez. Gün planını kaydedersen olay `simulation_runs.parameters.emergency_event` alanına veri kaydıyla aynı şekilde alınır; tarihsel Kaggle randevusu değiştirilmez.
6. **Bir slotu incele:** Overbook işaretini ve bekleme akışını göster. 08.15’in dahil olduğunu belirt.
7. **Sonuç tablosuna dön:** +3,25 hasta; +2,87 dk ortalama bekleme; −30,21 dk boş zaman; +0,74 dk mesai aşımı.
8. **Sınırlamayla bitir:** “Bunlar 20/25 dört saatlik senaryo sonuçları. Ortalama bekleme hedefi sağlandı; 38.497 hastadan yalnız biri 60 dakikadan uzun bekledi (60,4 dakika). Danışman senaryoya yüz geçerliği verdi; yerel ölçümle istatistiksel doğrulama yapılmadı.”

Canlı demo takılırsa sonuç uydurmayın; önceden ekran görüntüsü ve sonuç tablosu yedeği tutun. Bu rehber hazırlanırken canlı arayüz başlatılmadı; çalışma durumu yeniden doğrulanmadı.

---

## 15. Jüri soruları ve hazır cevaplar

### Sistem neyi tahmin ediyor?
Randevuya gelmeme olasılığını. Hastalık, aciliyet veya tedavi sonucunu tahmin etmiyor.

### Veri Türkiye’den mi?
Hayır. 2016’da Vitória, Brezilya’daki kamu kliniklerinden gelen açık veri. Türkiye için saha performansı iddia etmiyoruz.

### Neden Random Forest?
Zaman sıralı testte ROC-AUC 0,729 ve log-loss 0,423 verdi; karşılaştırılan adaylardan iyi sonuç verdi.

### AUC 0,729 ne demek?
Doğruluk değil, risk sıralaması metriği. No-show bir hastayı show-up olandan daha yüksek sıraya koyma başarısını ölçer.

### Neden canlı eşik %30, F1 eşiği %22?
%22 sınıflandırma için eğitim dışı tahminlerde F1’i en yüksek yapan eşik. %30 ek randevu kuralının ekipçe seçtiği işletim eşiği.

### %30’u geçince otomatik overbook mu?
Hayır. Slot kapasitesi ve mevcut rezervasyonların risk koşulu da gerekir; öğle arasından ve kapanıştan önceki son 3 slota ek randevu verilmez. Günlük sınır yoktur. Kural yalnızca aday hastanın riskinden ibaret değildir.

### Herkes gelirse ne olur?
Overbook edilmiş slotlarda bekleme yükselir. Slot başına en fazla 2 hasta alınır; günlük sınır yoktur. Uzun tekil bekleme riski bu yüzden ayrıca raporlanmıştır.

### Bekleme düştü mü?
Hayır. Güncel analitik deney ortalaması 1,04’ten 3,91 dakikaya yükseldi; fark +2,87 dakika. Görülen hasta arttı, boş zaman azaldı.

### Ortalama 3,91 ise herkes 15 dakikanın altında mı bekledi?
Hayır. Bekleme dağılımının ayrı 3000 oturumluk analizinde hastaların %6,86’sı 15 dakikayı aştı; 60 dakikayı aşan olmadı ve en uzun gözlem 45,70 dakikaydı. Ortalama uç örnekleri gizleyebilir.

### 15 dakika yasal/evrensel sınır mı?
Hayır. Proje ölçütü ortalama beklemenin 15 dakikanın altında kalması ve tekil beklemenin 60 dakikayı aşmamasıdır. Bunlar evrensel standart veya yerel klinik garantisi değildir.

### Muayene süresi 7,5–12,5 mi, 3–15 mi?
7,5–12,5 dakika tipiktir. Simülasyondaki çekiliş 3–15 dakika arasında sınırlandırılır; bir muayene en fazla 15 dakika sürer (14 Aralık 2026 kararı). Log-normal dağılımın parametre ortalaması 10 dakikadır; yerel klinik ölçümü değildir.

### Neden log-normal?
Pozitif ve sağa çarpık süreler üretebilen bir senaryo dağılımı olarak seçildi. 3–15 dakika sınırı uçları sınırlar. Türk kliniğine fit edilmiş dağılım değildir.

### 08.05’te gelen 08.00 hastasına ne olur?
08.15’e kadar slot hakkı korunur. Devam eden muayene bitince sıraya katılır; 08.15 dahil, sonrasında reddedilir. Sonraki slotlar kaymaz.

### Öncelikli hasta devam eden hastayı böler mi?
Yalnızca açıkça işaretlenmiş hayatı tehdit eden acil vaka böler. Acil vaka bitince önceki hasta kalan muayenesine devam eder. Sıradan rank 1 hastası aktif muayeneyi kesmez; sadece bekleyenler arasında öne geçer. Bu ayrı, sentetik bir doğrulama senaryosudur.

### Neden 40 slot var?
İnteraktif ekran 08.00–17.00’den bir saat öğle arasını çıkarır. 8 açık saat × saatte 5 adet 12 dakikalık slot = 40.

### Madem tam gün ekranı var, neden sonuç 20 slot?
Ana analitik deney 20 slot/25 talep ile dört saat. İnteraktif tam gün ekranı 40 slot/50 talep gösterir. Ana rapordaki sayıları tam gün sonucu diye sunmuyoruz.

### Saatler gerçek veri mi?
Hayır. Kaynak veri yalnızca tarih içeriyor. Kaydedilen simülasyon planındaki sentetik saatler ayrı tablolarda tutuluyor; tarihsel randevuyu veya model girdisini değiştirmiyor.

### SMS gerçekten gönderiliyor mu?
Hayır. Demo mesajı DB’de ve yönetim ekranında gösteriliyor; telefon ağı veya SMS sağlayıcısı yok.

### A/B deneyi SMS’in etkisini kanıtladı mı?
Hayır. Sistem grupları ve sonuç özetini destekleyen yapıyı içeriyor. Simülasyondaki SMS etkileri varsayımsal; gerçek etki ölçülmüş değil.

### Simülasyon doğrulaması kliniği doğruluyor mu?
Tek başına hayır. Elle hesaplanabilir örneklerde mekanik kuralları kontrol ediyor. Danışman senaryoya yüz geçerliği verdi; gerçek klinik davranışı için yerel ölçüm gerekir.

### Model geleceği gördü mü?
Ana model test ayrımı tarih sırasına göre. Hasta geçmişi rezervasyondan önceki kayıtları sayar. Ancak simülasyon risk havuzunun round-robin gün katlamasında bazı erken gün tahminleri için sonraki günlerin eğitimde bulunduğu görüldü. Earlier-days-only kontrolünde AUC 0,731’den 0,729’a; simülasyon farkları çok az değişmiş. Bu sınırlama raporda açıklanıyor.

### Hasta kendi risk puanını görüyor mu?
Hayır. Risk puanı hasta ekranında gösterilmez; iç karar akışında ve servis kayıtlarında kullanılır.

### Gerçek klinikte kullanıma hazır mı?
Prototip ve deney altyapısı var. Yerel doğrulama, kurum/danışman onayı, entegrasyon ve güvenlik çalışmaları olmadan gerçek klinikte kullanıma hazır iddiası yapmıyoruz.

---

## 16. Sunumda yanlış söylememek gerekenler

| Yanlış ifade | Doğru ifade |
|---|---|
| “Model %72,9 doğrulukla tahmin ediyor.” | “Test ROC-AUC 0,729; doğruluk ölçüsü değil.” |
| “Overbooking beklemeyi azalttı.” | “Bekleme ortalaması +2,87 dk arttı; boş zaman düştü.” |
| “Kimse 60 dakikadan fazla beklemiyor.” | “Dört saatlik 3000 oturumda 60 dakikayı aşan olmadı (en uzun 45,70 dk); bu bir garanti değildir, tam gün ekranında en uzun bekleme ayrıca izlenir.” |
| “SMS no-show oranını düşürdü.” | “Gerçek SMS yok; etki senaryosu varsayımsal.” |
| “Bu Türkiye’deki kliniği temsil ediyor.” | “Yerel veriyle doğrulanmamış senaryo.” |
| “Randevu saatleri Kaggle’dan.” | “Veride saat yok; saatler sentetik.” |
| “20/25 ile 40/50 aynı deney.” | “Biri dört saatlik analitik sonuç, biri tam gün etkileşimli varsayılan senaryo.” |
| “Öncelik sırası mevzuatça onaylı.” | “Ekip girdisi; kurum/mevzuat onayı ayrıca gerekir.” |
| “Yönetim KPI’ı gerçek bekleme sensörü.” | “Kayıtlı katılım ve varsayılan süreyle günü yeniden oynatıyor.” |
| “Ortalama 15’in altındaysa herkes 15’in altında.” | “Ortalama, tekil uzun beklemeleri göstermez.” |

### README’deki eski ifadeler

Kök [README](../README.md) bekleme ve boş zamanın ikisinin de iyileştiğini söyleyen eski bir paragraf içeriyor; güncel sonuçta bekleme **artıyor**. README durum tablosunda simülasyonun tek birime geçişini hâlâ devam ediyor gibi gösteren eski satır da var. Sunumda bu ifadeleri kopyalamayın.

[reproduction.md](reproduction.md), 22 Ekim 2026 tekrar üretim kaydına ait önceki sonuç sayılarını da tutuyor. Güncel sunum için [results-summary.md](results-summary.md), dağılım için [waiting-time-distribution.md](waiting-time-distribution.md) ve [experiment-results.md](experiment-results.md) esas alınmalı. Farklı tekrarların sayılarını tek tabloda karıştırmayın.

---

## 17. Danışman geri bildirimi ve kalan doğrulamalar

6 Aralık 2026 tarihli danışman geri bildirimi (o tarihteki senaryo ayarları):

1. Simülasyon senaryosu hedef birimi yansıtıyor.
2. Öğle arası 12.00–13.00 olacak.
3. Tam gün ekranı ölçekli kullanılacak: 32 slot, 40 talep, en fazla 8 ek randevu.
4. Muayene süresi dağılımı ve seçilen değerler bu senaryo için uygun bulundu. Projedeki parametreler: log-normal dağılım, 7,5 dakika parametre ortalaması, CV 0,5; 5–10 dakika tipik aralık, çekilişlerde 3–15 dakika sınırı.
5. Sonuçları birlikte yorumlamamız uygun bulundu: ortalama görülen hasta sayısı +2,78, ortalama bekleme +0,83 dakika, boş zaman −20,14 dakika, mesai aşımı +0,17 dakika.
6. Hayatı tehdit eden acil vaka devam eden muayeneyi böler. Acil vaka bittikten sonra hasta kalan muayenesine devam eder. Bu, sentetik bir simülasyon kuralıdır.
7. 16 slot/20 talep dört saatlik analitik deney ile 32 slot/40 talep tam gün etkileşimli ekran ayrımı uygun bulundu; sonuçları tek deney gibi göstermeyin.

Bu görüşme senaryoya yüz geçerliği sağlar; yerel ölçümle istatistiksel doğrulama sağlamaz. Yerel randevu/geliş/muayene verisi, öncelik kategorilerinin kurumca onayı ve ölçülmüş klinik sonuçlar hâlâ yoktur. Bu nedenle netleşmeyen varsayımları “literatürle kesin kanıtlandı” diye sunmayın.

14 Aralık 2026 güncellemesi (proje yöneticisinin kararları): bekleme hedefi tüm hastaların ortalaması için 15 dakikanın altıdır; tek bir hasta 15 dakikadan uzun bekleyebilir, ancak 60 dakikayı aşmamalıdır. Bir muayene en fazla 15 dakika sürer; simülasyon 3–15 dakika çeker. Günlük overbook sınırı yoktur; slot başına en fazla 2 hasta alınır. Öğle arasında aktif muayene tamamlanır ve 12.00’de bekleyen hastalar da görülür (#101, danışmanın 9 Aralık cevabı); hekim ardından molaya çıkar ve 13.00’te döner. Simülasyon bu iki bekleme ölçütünü ayrı gösterir; 60 dakika aşılırsa sonuç ölçüt ihlali olarak raporlanır.

15 Aralık 2026 güncellemesi (proje yöneticisinin kararı): her dört saatlik bloğun son 3 slotuna, yani öğle arasından ve kapanıştan önceki son 3 slota ek randevu verilmez; diğer slotlar ek randevuya açıktır. Danışman 9 Aralık’ta son slotlara ek randevu konmamasını istedi, sayı vermedi. Dört saatlik deneyde kuralın bedeli oturum başına 0,30 hasta (19,55 yerine 19,25), kazancı daha az mesai aşımıdır (3,64 yerine 2,26 dakika).

### Paylaşılan IEN iş listesiyle kaynakta görünen durum

Takım duyurusundaki #79, #80 ve #81 işleri 2 Aralık 2026'da PR #87 ile kapatıldı. GitHub'daki güncel durumlar bu güncellemede kontrol edildi.

- **#79 simülasyon doğrulaması ve talep varsayımı:** Varsayılan tam gün ekranı 50 istek / 40 slot gösteriyor; elle hesaplanabilir kontroller `simulation-validation.md` içinde. Danışman yüz geçerliği 6 Aralık 2026'da alındı. Bu geri bildirim yerel ölçüm veya istatistiksel klinik doğrulama değildir.
- **#81 seans parametrelerinin akademik dayanağı:** Kaynak değerlendirmesi karar/KPI belgelerinde yer alıyor. Danışman 6 Aralık’ta o tarihteki muayene süresi dağılımını uygun buldu; güncel 10 dakikalık parametre ve 3–15 dakika sınırı 14 Aralık’ta proje yöneticisinin kararıdır; kaynaklar yerel kliniğe istatistiksel uyum göstermez.
- **#80 simülasyon ve model testleri:** Simülasyon ve ML testleri `simulation/tests/` ve `ml/tests/` altındadır. CI, `pytest simulation` ve `pytest ml` komutlarını çalıştırır. `pytest ml` adımı 2 Aralık 2026'dan beri (`b33f050`) CI içindedir.

---

## 18. Sunum öncesi kontrol

- [ ] Veri kaynağını Vitória, Brezilya, 2016 diye tanımladım.
- [ ] AUC’yi accuracy diye söylemedim.
- [ ] 20/25 analitik koşulu ile 40/50 tam gün varsayılanını ayırdım.
- [ ] Beklemenin arttığını açıkça söyledim.
- [ ] Ortalama ile tekil bekleme dağılımını ayırdım.
- [ ] Ortalama hedefin <15 dakika, tekil bekleme tavanının 60 dakika olduğunu söyledim.
- [ ] 15 dakikanın evrensel standart olmadığını söyledim.
- [ ] Gerçek SMS gönderilmediğini belirttim.
- [ ] Sentetik saatlerin tarihsel veriyi değiştirmediğini anlattım.
- [ ] Öncelik listesini mevzuat onayı gibi sunmadım.
- [ ] Yerel doğrulama ve yüz geçerliği açığını anlattım.
- [ ] Docker servisleri ve DB seed’i önceden hazır.
- [ ] 12.00’deki aktif muayene ve bekleyen hastalar bitmeden hekim molaya çıkmıyor; 13.00’te dönüyor ve öğleden sonra slotları 13.00’te başlıyor.
- [ ] Acil vaka demosu için 6 Haziran 2016'yı seçtim; 08.16 sentetik olayını, kesintiyi ve devam akışını gösterdim.
- [ ] Gösterilecek tarih, kural ve risk kaynağı belli.
- [ ] Sonuç tablosu/ekran görüntüsü yedeği hazır.
- [ ] Ekranda secret veya özel veri yok.

README’deki docker compose down -v komutu yerel veritabanı volume’unu siler. Demo ortamını sıfırlamak için gerekebilir; normal açılış adımı değildir. Etkisini bilmeden çalıştırmayın.

---

## 19. Sunum sırasında açılacak kaynaklar

| Konu | Kaynak |
|---|---|
| Kapsam, teknoloji, kurulum | [README.md](../README.md) |
| Model özellikleri ve SMS dışlama nedeni | [features.md](features.md) |
| Ekip kararları | [decision-list.md](decision-list.md), [decisions.json](decisions.json) |
| Model metrikleri ve eşik | [model-comparison.md](model-comparison.md) |
| Ana simülasyon sonuçları | [results-summary.md](results-summary.md), [experiment-results.md](experiment-results.md) |
| Tekil bekleme dağılımı | [waiting-time-distribution.md](waiting-time-distribution.md) |
| Mekanik doğrulama ve yüz geçerliği | [simulation-validation.md](simulation-validation.md) |
| Zaman sızıntısı kontrolü | [temporal-leakage-check.md](temporal-leakage-check.md) |
| KPI | [kpi-definitions.md](kpi-definitions.md) |
| API ve ortak DB | [api-contract.md](api-contract.md) |
| Model eğitimi | [ml/evaluate_models.py](../ml/evaluate_models.py) |
| Simülasyon motoru/ekranı | [simulation/clinic_sim.py](../simulation/clinic_sim.py), [simulation/app.py](../simulation/app.py) |
| Web randevu akışı | [appointments.py](../web/backend/web_backend/appointments.py) |
| Overbooking kuralı | [rules.py](../overbooking-service/overbooking_service/rules.py) |

## Son ezber cümlesi

> **“Model olasılık tahmin eder; kural bunu sınırlı bir randevu kararına dönüştürür; simülasyon kararın kapasite ve bekleme üzerindeki varsayımsal etkisini ölçer. Sonuçlarımız yerel klinik ölçümü değil, açık deney koşullarının sonucudur.”**
