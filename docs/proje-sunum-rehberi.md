# Proje Sunum Rehberi

> Rehber 25 Aralık 2026 tarihinde güncellendi. Danışman senaryoyu 6 Aralık'ta değerlendirdi; yeni slot kurallarını, muayene süresini ve slot kaymasını 16 Aralık'ta onayladı. Danışman onayı bekleyen ayar kalmadı. Sunumdan önce sonuç tablosunu ve canlı arayüzü yeniden kontrol edin.

## Bu dosya nasıl çalışılır?

Önce 30 saniyelik anlatımı, sonra proje akışını ve sonuçları çalışın. Sunumun akışı 14. bölümde, jüri soruları 15. bölümdedir; ikisini de sesli prova edin. Ayrıntılar için bölüm sonlarındaki kaynaklara bakın.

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
- Sonuçları grafikler, istatistikler ve hazır cümlelerle açıklayan simülasyon ekranı.
- Yönetim ekranında KPI, karar, demo SMS ve A/B özeti.
- Docker Compose ile servisleri birlikte çalıştırma düzeni.

### Gerçek saha sisteminde olmayanlar

- Hastane bilgi sistemi entegrasyonu.
- Türk hastalardan toplanmış ve yerel olarak doğrulanmış model verisi.
- Gerçek telefon numarası/SMS sağlayıcısına mesaj gönderimi.
- Ölçülmüş muayene başlama-bitiş saatlerine dayalı canlı KPI.
- Teşhis, aciliyet veya klinik triyaj.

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
    ADM -->|giriş hesapları| WB
    M[ML eğitim ve dışa aktarma] -->|model dosyası| OS
    M -->|risk ve sonuç verisi| SIM[SimPy simülasyonu]
    SIM -->|kaydedilen gün planları| DB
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

Veri kümesi randevu tarihini içerir, gün içindeki randevu saatini içermez. 08.00, 08.12 gibi simülasyon saatleri gerçek hasta saatleri değil; deney için oluşturulmuş sentetik saatlerdir.

Temizleme adımında alan adları standartlaştırılır, tarihler çözümlenir, randevuya kalan gün ve hafta günü hesaplanır. Randevu günü rezervasyon gününden önce olan 5 satır ve yaşı −1 olan 1 satır dışarıda bırakılır. Temiz veriye raporlama için General Practice birimi ve yaş grubu eklenir; bunlar model özellikleri değildir.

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

### Olasılıklar gerçekleşenle uyumlu mu?

AUC yalnızca sıralamayı ölçer. Kural ise olasılığın kendisini %30 ile karşılaştırır. Bu yüzden tahmin edilen olasılıklar gerçekleşen orana yakın olmalıdır. 27 günün tamamında:

- **Ortalama hata:** +0,02 puan; %95 güven aralığı −0,89 ile +0,93 arası. Aralık sıfırı içeriyor.
- **Kalibrasyon hatası (ECE):** 0,52 puan. Projenin sınırı 2 puandır.
- **Kalibrasyon eğimi:** 1,03. İdeal değer 1’dir.

Sonuç: Olasılıklar bu veri için kuralda kullanılabilecek kadar doğru. Yerel bir klinik için yeniden kontrol gerekir.

Ayrıntılar: [model-comparison.md](model-comparison.md), [calibration-check.md](calibration-check.md), [eğitim kodu](../ml/evaluate_models.py).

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
4. Backend, bu kontrollerden geçen her istek için overbooking servisine danışır.
5. Servis hastanın özelliklerini/geçmişini okur, no-show riski üretir ve slot kuralını uygular.
6. İzin verilirse backend randevuyu kaydeder. Ardından olay servise iletilir.
7. İptalde randevu silinir ve henüz gönderilmemiş demo mesajlar iptal edilir.

Bir hasta aynı birimde aynı klinik gününde ikinci randevuyu alamaz. “Gelmedi” işareti randevu saatinden önce verilemez. Bunlar web randevu uygulamasının kurallarıdır; IEN simülasyon kuralından ayrıdır.

Overbooking servisi yanıt veremezse backend en fazla 3 saniye bekler. Servis yokken boş slot randevusu devam edebilir; dolu slota ek hasta verilmez.

### Demo günleri

Projede canlı bir klinik yok. Sayfalar boş kalmasın diye overbooking servisi, veri setindeki randevuları bugünün çevresindeki günlere taşır. Her birini modelden, kuraldan ve mesaj akışından geçirerek kaydeder. Böylece son 30 gün ve önümüzdeki dört hafta dolar. Hasta, randevunun kaç gün önce alındığı ve hastanın gelip gelmediği gerçek kayıttır; saatler demo için seçilir, çünkü veri setinde randevu saati yoktur. Veri setinin tabloları değişmez.

Bu günler sistemin nasıl çalıştığını gösterir, projenin sonucu değildir. Teslim edilen model veri setinin bütün günleriyle eğitildi; buradaki riskler modelin başarısını ölçmez. Hastaların gelip gelmediği eski kayıtlardan geldiği için demo mesajlarından etkilenemez; A/B özetinde bu yüzden fark beklenmez.

Kaynak: [web backend randevu akışı](../web/backend/web_backend/appointments.py), [API sözleşmesi](api-contract.md), [demo günleri](../overbooking-service/README.md#demo-days).

---

## 8. Overbooking kuralı

**Overbooking**, bir slota kapasitesinden fazla randevu eklemektir. Normal slot kapasitesi 1, varsayılan üst sınır 2 kişidir; yani slot başına en fazla bir ek hasta.

Canlı eşik kuralı:

1. Slot boşsa normal randevu verilebilir.
2. Slot üst kapasitesine ulaşmışsa yeni randevu reddedilir.
3. Öğle arasından hemen önceki slota ek randevu verilmez. Ardışık slotlar overbook edilmez. Günün son üç slotundan en fazla biri overbook edilebilir. Boş slotlar normal randevuya açıktır.
4. Diğer slotlar doluysa, hâlihazırda rezerve edilmiş kişilerin no-show riskleri değerlendirilir. Hepsi eşiğe eşit veya üzerindeyse ek randevu mümkün olabilir.
5. Günlük ek randevu sınırı yoktur (14 Aralık 2026 kararı); sınırı slot kapasitesi ve 3. maddedeki kurallar belirler (danışman onayı: 16 Aralık 2026).
6. Karar, gerekçe, eşik ve model sürümü kaydedilir.

Örnek: Eşik %30. Dolu slotta bulunan hastalardan birinin riski %18 ise slot ek hastayı alamaz. Mevcut hastaların hepsi %30 veya üzerindeyse, slot kapasitesi de uygunsa ek randevu kabul edilebilir.

**Teknik nüans:** Servis yeni aday için de risk tahmini hesaplayıp kayda alır. Ancak slotun ek kişiye uygunluğu, mevcut rezervasyonların risk koşuluyla belirlenir. “Adayın riski %30’u geçtiği için tek başına overbook ediliyor” diye anlatmayın.

**%75 kararı:** Art arda üç slotun riskleri toplamı %75’i geçiyorsa birinde ek randevu olmaz. Ardışık slotlar overbook edilmediği için üç slottan en az biri zaten her durumda ek randevusuz kalır. Bu yüzden kodda ayrı bir %75 kontrolü yoktur.

### Eşikleri birbirine karıştırmayın

| Senaryo | Plan | Talep | Günlük ek randevu sınırı |
|---|---:|---:|---:|
| Ana IEN analitik sonuçları | 20 × 12 dk | 25 | Yok |
| Etkileşimli tam gün varsayılanı | 40 × 12 dk | 50 | Yok |
| Etkileşimli şablon 2 ve 3 | 40 × 12 dk | 50 | Yok |
| Web uygulamasının demo günleri | 20 × 12 dk, 08.00–12.00 | Günde 25 | Yok (servis kuralı) |

Ana araştırma sonucu **20 slotluk dört saatlik** analitik oturuma aittir. Etkileşimli tam gün varsayılanı ile şablon 2 ve 3, 40 slot × 12 dakika kullanır. Hiçbirinde günlük ek randevu sınırı yoktur (14 Aralık 2026 kararı). Danışmanın 16 Aralık 2026’da onayladığı slot kısıtları serviste, dört saatlik deneylerde ve simülasyon ekranında uygulanır. Analitik oturum ile tam gün farklı kapsamları temsil eder.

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
- Ardışık slotlar overbook edilmez. Öğle arasından hemen önceki slot kapalıdır. Son üç slotta en fazla bir overbook olur. Dört saatlik oturum sabah bloğu sayılır; son slotu öğle öncesi slottur.

### Ekrandaki interaktif simülasyon: tam gün

Ekran 08.00–17.00 arasındadır. Danışmanla kararlaştırılan öğle arası 12.00–13.00'tür. Böylece 8 açık saat, 40 adet 12 dakikalık slot, 20 sabah ve 20 öğleden sonra slotu bulunur. İlk öğleden sonra slotu 13.00'tür. Varsayılan talep 50’dir; günlük overbook sınırı yoktur.

Geçmiş veri gün içi saat içermediğinden slot saatleri sentetiktir. Bu saatler yalnızca simülasyon planında kullanılır.

Ekran geçmiş randevu kayıtlarını 50 istekli oturumlara bölebilir. Bu, klinik gerçekten günde 50 yeni talep aldı anlamına gelmez. Bu, senaryo girdisidir.

### Ekranın sekmeleri ve yorum kutuları

| Sekme | Ne gösterir? |
|---|---|
| Bir odanın günü | Bir odayı dakika dakika izletir ve aynı günün kuralsız haliyle karşılaştırır |
| Tüm odalar ve sonuçlar | Bir günün veya 27 günün bütün odalarını kuralsız planla karşılaştırır; 60 dakikadan uzun bekleyen hastaları sayar |
| İstatistiksel veriler | Ortalama tahmin hatasını ve güven aralığını, günlük gelmeme oranının kontrol grafiğini ve kuralın 500 eşli gündeki etkisini verir |
| Model Kalibrasyon Kontrolü | Tahmin edilen riski gerçekleşen oranla karşılaştırır |

**Replikasyon testi** düğmesi 27 günün tamamını yeni rastgele sayılarla tekrar çalıştırır. Önce 5 pilot tur çalışır, sonra gereken tur sayısı hesaplanır. Varsayılan ayarlarda 14 tur gerekir; test yaklaşık 3 dakika sürer.

**Yorum** kutuları sonuçları Türkçe açıklar. Cümleler hazırdır: program sonuca uyan cümleyi seçer ve o çalıştırmanın sayılarını yerine yazar. Aynı sonuç her zaman aynı yorumu verir. Programda dil modeli (LLM) yoktur; program taşınabilir kalsın diye böyle karar verildi.

### Sentetik saatlerin DB’ye yazılması

Sadece açıkça kaydedilen simülasyon planı sentetik saatleri `simulation_runs` ve `simulation_appointment_assignments` tablolarında saklar. Tarihsel randevu tarihini, ML özelliğini veya simülasyon dışı hesabı değiştirmez. Sıradan interaktif çalışma kayıtlı plan oluşturmaz.

### Geliş ve hizmet süresi varsayımları

- Veri tabanlı koşuda risk ve gerçek show/no-show sonucu, modelin görmediği geçmiş kayıtların tahmin ve sonucundan örneklenir.
- Empirik risk yoksa Beta(2,8) dağılımı kullanılabilir; ortalama risk %20’dir.
- Geliş sapması: ortalaması 0, standart sapması 4 dakika olan normal dağılım.
- Randevu saatinden erken muayene başlatılmaz.
- Muayene: 5–15 dakika arasında kesilmiş normal dağılım. Kesilme sonrası ortalama 10,7 dakika. Kesilmeden önceki standart sapma 4,64 dakika.
- 7,5 ve 12,5 dakika, duyarlılık analizinde denenen düşük ve yüksek ortalamalardır.
- Ortalama bekleme hedefi 15 dakikanın altıdır. Tek hasta 15 dakikadan uzun bekleyebilir; 60 dakikayı aşması ölçüt ihlalidir.
- Hekim 12.00’de muayenedeyse hastayı bölmeden bitirir; 12.00’de bekleyen hastaları da görür, sonra molaya çıkar ve 13.00’te döner (#101, danışmanın 9 Aralık cevabı). 12.00’den sonra hazır olan hasta 13.00’ü bekler. 12.00’den sonra muayeneye harcanan süre boş zaman veya öğle arası sayılmaz.

Bu sayılar yerel klinikte ölçülmüş değildir. Kesilmiş normal dağılım seçilen sınırları korur. Konum parametresi, kesilme sonrası ortalama 10,7 dakika olacak şekilde ayarlanır. Yerel kliniğe istatistiksel uyum doğrulanmamıştır.

### Parametre kaynaklarının sınırı

- Güncel analitik senaryo 20 slot × 12 dakika, tam gün ekranı 40 slot × 12 dakikadır. KPI belgesi bu slot süresi için İngiltere’deki aile hekimliğini örnek verir: 10 dakikalık randevu, ortalama 9,2 dakika yüz yüze muayene. Önceki 15 dakikalık slotun örneği beş ABD birimindeki bir birinci basamak çalışmasıydı; kaynağı karar listesinin 7. bölümündedir. Bunlar Türkiye geneli standardı değildir.
- Güncel muayene süresi ortalaması 10,7 dakikadır. KPI belgesindeki 2008 Türkiye aile hekimliği araştırması 10,7 dakika ortalama, 4,64 dakika standart sapma ve 3–30 dakika aralık bildirir; düşük yanıt oranı ve farklı dönem/ortam nedeniyle yerel kliniğe istatistiksel uyumu kanıtlamaz.
- 0 ortalama ve 4 dakika standart sapmalı normal geliş sapması basitleştirmedir; yerel geliş saati verisi yoktur. KPI belgesindeki İtalya çalışması gelişlerin normal dağılmadığını bildirir; bu çalışma seçilen normal dağılımı kanıtlamaz.
- Güncel analitik koşul 25 istek/20 slot; tam gün varsayılanı 50 istek/40 slot. Ortalama bekleme hedefi <15 dakika, tekil bekleme üst sınırı ≤60 dakikadır. Bunlar yerel talep ölçümü veya evrensel bekleme standardı değildir.

Ayrıntılı kaynak ve sınırlama notları: [KPI tanımları](kpi-definitions.md) ve [ekip karar listesi](decision-list.md).

### 08.00 randevusuna 08.05’te gelen hasta

08.00 slotunun hakkı 08.15’e kadar korunur:

- 08.05’te gelirse, devam eden muayene bitince bekleyen sıraya katılır.
- 08.15 tam sınırdır ve kabul edilir.
- 08.15:01’den sonra gelirse reddedilir.
- Sonraki randevuların saati bu gecikme nedeniyle değişmez.

### Slot kayması

Bir slotta iki hasta da gelirse ikinci hasta birincinin ardından görülür. Sonraki slot planlanan saatinde başlayamaz. Oda, önceki hastalar yüzünden slotun planlanan başlangıcından kaç dakika sonra boşalıyorsa **slot kayması** odur (danışman onayı: 16 Aralık 2026).

- Randevu saatleri aynı kalır; yalnızca gerçek başlangıç kayar.
- Hasta gelmeyen bir slot veya kısa süren bir muayene kaymayı azaltır.
- Hastanın kendi geç gelişi kayma sayılmaz.
- Ekran, oda boşaldığı anda slot saatinin altına “Kayma +N dk” yazar.
- Gün sonu satırı kayan slot sayısını, ortalama ve en uzun kaymayı verir. Aynı ölçüler “Kural yok ile karşılaştırma” penceresinde ve bütün odaların sonuçlarında da vardır. “Replikasyon testi” ortalama kaymanın güven aralığını da verir.

Dört saatlik analitik oturumda ortalama kayma 1,89 dakikadan 5,35 dakikaya çıkar.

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

| Ölçü | Kural yok | %30 eşik ve güncel slot kısıtları | Fark |
|---|---:|---:|---:|
| Görülen hasta | 16,00 | 19,13 | +3,13; yaklaşık +%20 |
| Ortalama bekleme | 1,39 dk | 5,27 dk | +3,88 dk |
| Oturumdaki en uzun bekleme | 6,48 dk | 15,99 dk | +9,52 dk |
| Ortalama slot kayması | 1,89 dk | 5,35 dk | +3,45 dk |
| Oda boş zamanı | 70,91 dk | 40,99 dk | −29,93 dk |
| Mesai aşımı | 2,23 dk | 5,79 dk | +3,56 dk |
| Kullanım oranı | 0,71 | 0,85 | +0,14 |
| Geç geliş nedeniyle reddedilen | 0,002 | 0,003 | +0,001 |

Bekleme 1,39 dakikadan 5,27 dakikaya çıktı. Görülen hasta sayısı arttı ve boş zaman azaldı. Sonuç kazanç ve bedellerin birlikte değerlendirilmesidir.

### Ortalama tüm hastaları anlatmaz

3000 eşli dört saatlik oturumluk bekleme dağılımında seçilen kural için:

- Medyan: 2,65 dakika.
- 90. yüzdelik: 15,06 dakika.
- 95. yüzdelik: 19,40 dakika.
- 99. yüzdelik: 28,32 dakika.
- 15 dakikadan uzun bekleyen hasta: %10,11.
- 60 dakikadan uzun bekleyen hasta: yok (%0,00); en uzun gözlenen bekleme 50,42 dakika.
- Hiçbir oturumda 60 dakika sınırı aşılmadı.

Ortalama bekleme 5,46 dakika ile 15 dakikanın altındadır ve bu 3000 oturumda hiçbir hasta 60 dakikayı aşmadı. Bu sonuçlar dört saatlik analitik senaryoya aittir. Tam günde durum farklıdır; sonraki bölüme bakın. 15 dakikayı aşan beklemeler overbook edilmiş slotlardaki hastalarda daha sıktır (%12,70; diğer hastalarda %9,01).

### 60 dakika sınırı

| Kapsam | 60 dakikadan uzun bekleyen | En uzun bekleme |
|---|---:|---:|
| Dört saatlik ana deney, 2000 oturum | 38.263 hastada 0 | 51,4 dk |
| Dört saatlik bekleme dağılımı, 3000 oturum | 57.404 hastada 0 | 50,4 dk |
| Şablon sayfası, 27 günün kayıtlarından 4.434 dört saatlik oturum | 84.565 hastada 5 | 66,1 dk |
| Tam gün, 27 günün tamamı | yaklaşık 85.068 hastada ortalama 31,7 (%0,037) | 89,8 dk |

Tam gün satırı 14 turun ortalamasıdır; turlardaki sayı 5 ile 49 arasında değişir. Kural olmadan ortalama 1,1 hasta sınırı aşar.

Uzun beklemelerin iki nedeni vardır:

- **Birikme (30,6 hasta):** Önceki hastalar sırayı geciktirir. Çok önceden alınan randevuların riski daha yüksektir ve bu randevular ilk slotlara yerleşir. Ek randevuların çoğu bu yüzden sabaha düşer ve kuyruk öğleye kadar uzar.
- **Öğle arası (1,1 hasta):** Hasta sabah randevusuna 12.00’den sonra gelir. Sabahın son hastası da görülmüşse 13.00’ü bekler. Bu durum kural olmadan da olur.

Bu hastalar sonuçtan çıkarılmaz. Hiçbir bekleme kısaltılmaz ve süre öğlen sıfırlanmaz. Proje yöneticisi 17 Aralık 2026’da bu durumların raporlanıp açıklanmasına, yeni kural eklenmemesine karar verdi.

### Ek bir hasta başına bekleme maliyeti

3000 oturumluk ayrı bekleme-maliyet analizinde kural oturum başına 3,15 ek hasta görür. Toplam hasta beklemesi yaklaşık 81,9 hasta-dakika artar. Ek görülen hasta başına yaklaşık 26,0 toplam bekleme dakikası düşer. Mesai aşımı farkı yaklaşık 3,42 dakikadır.

**Hasta-dakika**, farklı hastaların beklemelerinin toplamıdır. İki hasta 5’er dakika beklediyse toplam 10 hasta-dakika eder.

### Sayıları karıştırmayın

- Ana politika karşılaştırması 2000 oturum; bekleme dağılımı 3000 oturumdur. Ufak sayı farkları beklenebilir.
- 20/25 dört saatlik ana deney, 40/50 tam gün varsayılan arayüz koşusuyla aynı değildir. Şablon 2 ve 3 de 40 slot × 12 dakika kullanır.
- Güncel sonuçlar risk havuzu, 12 dakika slot, 10,7 dakika ortalama, 5–15 dakika sınırı, gecikme dağılımı ve talep varsayımına bağlıdır. Önceki sonuç tabloları önceki parametrelerle üretilmiştir.
- 7,5 dakika muayene süresi varsayımında bekleme farkı +0,86 dakika; 12,5 dakikada +8,36 dakika olmuştur.
- Oturum sayıları yeterlidir. Farkı %10 hata payıyla ölçmek için deneylerin en çok 347 oturuma ihtiyacı var; hepsi 500 veya daha fazla oturumla çalışır.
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
| Slot kayması | Odanın, önceki hastalar yüzünden slotun planlanan başlangıcından sonra dolu kaldığı süre (yalnızca simülasyonda) |
| Boş zaman | Planlı oturumda odanın hastasız kaldığı süre |
| Mesai aşımı | Odanın plan sonundan sonra çalıştığı süre |
| Kullanım | Muayene süresi / planlı oturum süresi |
| Overbook slot | Birden fazla randevu verilmiş slot |

Yönetim ekranındaki KPI **gerçek başlangıç/bitiş sensör ölçümü değildir**. Web uygulaması muayenenin gerçek başlangıç ve bitiş saatini saklamaz. `GET /kpi` günü modelleyerek tekrar oynatır: `attended=true` işaretlileri slot sırasına koyar, varsayılan 10,7 dakika hizmet verir ve zamanında geldiklerini varsayar. Katılımı işaretlenmemişler görülen sayılmaz.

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

## 14. Jüri sunumu için 10 dakikalık akış

Sunum 10 dakikadır, ardından sorular gelir. Bölüm sırası jüri şablonundaki sıradır. Sunum dosyasında 21 ana slayt ve sorular için 6 yedek slayt vardır; dosya repoda değildir. Herkes kendi iş paketini anlatır, ortak slaytları kimin anlatacağına ekip karar verir. Süreler öneridir, provada ayarlayın.

| Slayt | Süre (dk) | Ne anlatılır? |
|---|---:|---|
| 1–2: Kapak, içerik | 0,5 | Proje ve ekip |
| 3–5: Problem, risk, amaç | 1,5 | Gelmeyen hasta odayı boş bırakır; her saate iki hasta yazmak kuyruk yaratır. Risk randevu anında bellidir. Araştırma sorusu |
| 6–7: Ekip, literatür | 1 | Görev dağılımı ve literatürdeki boşluk |
| 8–10: Veri ve yöntem, kural, sistem | 2 | Tarih sıralı test, %30 eşiği ve üç slot kuralı. Servis ile simülasyon aynı kuralı uygular |
| 11–13: Uygulama | 3 | Canlı gösterim: aşağıdaki üç adım |
| 14–16: Sonuçlar, doğrulama | 1 | +3,13 hasta ve −29,93 dk boş zaman; bedeli +3,88 dk ortalama bekleme ve +3,56 dk mesai aşımı |
| 17–19: Tartışma, sonuç, gelecek çalışma | 1 | Sınırlar ve kapanış cümlesi |

Kaynaklar slaytı (20) okunmaz. Son slayt (21) sorular boyunca ekranda kalır.

### Canlı gösterim

1. **Randevu ve departman ekranı (slayt 11).** [Demo hesaplarından](../README.md#getting-started) 18 randevusunun hiçbirine gelmemiş hastayla girin. “Randevu al” sayfasında boş saati olan son haftaya gidip bir saat alın. Sonra 70 randevusunun hepsine gelmiş hastayla girip aynı saati isteyin. İlk hastanın riski %30’un üstünde olduğu için sistem ikinci hastayı kabul eder; hastalar ekranda risk görmez. Ardından departman hesabıyla “Günlük program” sayfasını açın ve bugünün son hastalarından birini “Geldi” diye işaretleyin.
2. **Karar günlüğü ve göstergeler (slayt 12).** Yönetim panelinde “Model kararları” sayfasını açıp randevu alınan günü seçin. İlk hasta “Normal randevu”, ikincisi “Ek randevu” olarak gerekçesiyle görünür. “Göstergeler” sayfasında günün doluluğunu, boş süresini, fazla mesaisini ve ortalama beklemesini gösterin.
3. **Simülasyon (slayt 13).** Program 6 Haziran 2016 ile ve kararlaştırılan ayarlarla açılır. “Simülasyonu başlat” ile bir odayı kısaca oynatın, “Seçilen kural” ile “Kural yok” arasında geçin. “Tüm odalar ve sonuçlar” sekmesinde farkları ve “Yorum” kutusunu gösterin.

Sunumdan önce:

- Bütün sayfaları açıp giriş yapın. Bir tarayıcıda aynı anda tek bir web hesabı açık kalır; ikinci hastayı gizli pencerede, departmanı başka bir tarayıcıda açarsanız sunumda çıkış yapmanız gerekmez.
- Yönetim paneline sunumdan hemen önce girin; oturum 60 dakika sonra kapanır.
- Seçilen gün iki hastadan birinde kapalıysa o gün zaten bir randevusu vardır; başka bir gün seçin.
- Replikasyon testini gösterecekseniz önceden çalıştırın, yaklaşık 3 dakika sürer.
- Canlı sistem takılırsa slaytlardaki ekran görüntüleriyle devam edin, sonuç uydurmayın.

Web uygulaması, yönetim paneli ve simülasyon ekranı 23 Aralık 2026’da sıfırdan kurulan bir kopyada, tarih 29 Aralık’a alınarak bütün sayfalarıyla denendi. Sunumdan önce sunum bilgisayarında da kontrol edin ([hazırlık adımları](#sunum-bilgisayarını-hazırlama)).

### Kapanış cümlesi

> “Bunlar 20 slotluk ve 25 istekli dört saatlik senaryonun sonuçlarıdır. Ortalama bekleme 15 dakikanın altında kaldı. Ayrı 3000 oturumda en uzun bekleme 50,42 dakikaydı; tam günde hastaların %0,037’si 60 dakikayı aştı. Danışman senaryoya yüz geçerliği verdi. Yerel ölçümle istatistiksel doğrulama yapılmadı.”

### Sorulursa nerede gösterilir?

| Konu | Yer |
|---|---|
| Slot kayması | İki hastanın geldiği bir slottan sonraki “Kayma +N dk” yazısı ve gün sonu satırı |
| Bekleyen hasta ve riski | “Sonraki beklemeyi göster” düğmesi. Hastaya tıklayınca gözlenen sonuç ve bütün gelmeme olasılığı tahminleri açılır |
| Rastgelelik | “Yeni rastgele örnek” aynı günü yeni geliş ve muayene süreleriyle oynatır |
| Geç gelen hasta | 08.15 dahildir; daha geç gelen görülmez |
| Öğle arası | 12.00’de muayenedeki ve bekleyen hastalar bitince hekim molaya çıkar, 13.00’te döner |
| Acil vaka | 6 Haziran 2016, “1. oda”, “Tek adım (+1 dk)”. 08.16’daki 5 dakikalık sentetik vaka muayeneyi böler, hasta sonra kaldığı yerden devam eder. Düğmesi veya ayarı yoktur ve tüm günlerin hesabına girmez. Gün planı kaydedilirse `simulation_runs.parameters.emergency_event` alanına yazılır; tarihsel randevular değişmez |
| Model | [Model karşılaştırması](model-comparison.md). AUC doğruluk oranı değildir, test tarih sıralıdır |
| Başka kurallar, şablonlar, varsayımlar | Yedek slaytlar 22, 23 ve 24 |
| Yük testi, gelmeme oranının seyri, hatırlatma | Yedek slaytlar 25, 26 ve 27 |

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
Hayır. Slot kapasitesi ve mevcut rezervasyonların risk koşulu da gerekir; öğle arasından hemen önceki slota ek randevu verilmez. Ardışık slotlar overbook edilmez ve günün son üç slotundan en fazla biri overbook edilir. Günlük sınır yoktur. Kural yalnızca aday hastanın riskinden ibaret değildir.

### Herkes gelirse ne olur?
Overbook edilmiş slotlarda bekleme yükselir. Slot başına en fazla 2 hasta alınır; günlük sınır yoktur. Uzun tekil bekleme riski bu yüzden ayrıca raporlanmıştır.

### Bekleme düştü mü?
Güncel analitik deney ortalaması 1,39’dan 5,27 dakikaya yükseldi. Fark +3,88 dakikadır. Görülen hasta arttı, boş zaman azaldı.

### Ortalama 5,27 ise herkes 15 dakikanın altında mı bekledi?
Hayır. Ayrı 3000 oturumluk analizde hastaların %10,11’i 15 dakikayı aştı. 60 dakikayı aşan olmadı ve en uzun gözlem 50,42 dakikaydı. Ortalama uç örnekleri gizleyebilir.

### Tam günde 60 dakikayı aşan hasta var mı?
Evet, çok az. 27 günde yaklaşık 85.068 hastanın ortalama 31,7’si (%0,037) 60 dakikadan uzun bekliyor. En uzun bekleme 89,8 dakika. Bunun nedeni çoğunlukla sabah kuyruğunun öğleye kadar birikmesi. Bu hastaları sayıp açıkladık, onlar için ek kural koymadık.

### Kaç tekrar yaptınız, yeterli mi?
Ana deneyde 2000 oturum var. Farkı %95 güvenle ve %10 hata payıyla ölçmek için 326 oturum yeterli. Tam gün testinde bir tur 27 günün tamamıdır; gereken tur sayısını program hesaplar, varsayılan ayarlarda 14 tur çıkar.

### Şablonları yarıştırdınız mı?
Hayır. 12 dakikalık slot bir proje kararıdır; 10,7 dakikalık ortalama muayeneye yakındır. Sonuç sayfası bu şablonu işaretler. Diğer şablonları aynı 25 istekle yanında gösterir, kazanan seçmez.

### 15 dakika yasal/evrensel sınır mı?
Hayır. Proje ölçütü ortalama beklemenin 15 dakikanın altında kalması ve tekil beklemenin 60 dakikayı aşmamasıdır. Bunlar evrensel standart veya yerel klinik garantisi değildir.

### Muayene süresinin sınırları ve ortalaması nedir?
Güncel simülasyonda süre 5–15 dakika arasındadır. Kesilmiş dağılımın ortalaması 10,7 dakikadır. 4,64 dakika kesilmeden önceki normal dağılımın standart sapmasıdır. Çekilen sürelerin standart sapması 2,62 dakikadır. 7,5 ve 12,5 dakika yalnızca duyarlılık analizinde denenen ortalamalardır.

### Neden kesilmiş normal?
5–15 dakika aralığında süreler üretir. Kesilme sonrası ortalama 10,7 dakika olacak şekilde konum ayarlanır. 4,64 dakika kesilmeden önceki standart sapmadır. Yerel klinik verisine uyum doğrulanmamıştır.

### 08.05’te gelen 08.00 hastasına ne olur?
08.15’e kadar slot hakkı korunur. Devam eden muayene bitince sıraya katılır; 08.15 dahil, sonrasında reddedilir. Sonraki randevuların saati değişmez.

### Slot kayması nedir?
Önceki hastalar yüzünden odanın bir slotun planlanan başlangıcından kaç dakika sonra boşaldığıdır. Çoğunlukla iki hastanın geldiği slotlardan sonra görülür. Randevu saatleri aynı kalır. Simülasyon kaymayı gün boyunca izler; kayan slot sayısını, ortalama ve en uzun kaymayı verir.

### %75 kuralı nerede?
Art arda üç slotun riskleri toplamı %75’i geçiyorsa birinde ek randevu olmaz. Ardışık slotlar overbook edilmediği için bu her zaman sağlanır. Kodda ayrı bir kontrol yoktur.

### Öncelikli hasta devam eden hastayı böler mi?
Yalnızca açıkça işaretlenmiş hayatı tehdit eden acil vaka böler. Acil vaka bitince önceki hasta kalan muayenesine devam eder. Sıradan rank 1 hastası aktif muayeneyi kesmez; sadece bekleyenler arasında öne geçer. Bu ayrı, sentetik bir doğrulama senaryosudur.

### Neden 40 slot var?
İnteraktif ekran 08.00–17.00’den bir saat öğle arasını çıkarır. 8 açık saat × saatte 5 adet 12 dakikalık slot = 40.

### Madem tam gün ekranı var, neden sonuç 20 slot?
Ana analitik deney 20 slot/25 talep ile dört saat. İnteraktif tam gün ekranı 40 slot/50 talep gösterir. Ana rapordaki sayıları tam gün sonucu diye sunmuyoruz.

### Saatler gerçek veri mi?
Hayır. Kaynak veri yalnızca tarih içeriyor. Kaydedilen simülasyon planındaki sentetik saatler ayrı tablolarda tutuluyor; tarihsel randevuyu veya model girdisini değiştirmiyor.

### Web ekranındaki randevular gerçek mi?
Hastalar ve gelip gelmedikleri veri setindeki gerçek kayıtlar. Tarihleri bugünün çevresine taşındı, saatleri demo için seçildi. Her istek modelden ve kuraldan geçti. Bu günler projenin sonucu değil, sistemin gösterimi.

### SMS gerçekten gönderiliyor mu?
Hayır. Demo mesajı DB’de ve yönetim ekranında gösteriliyor; telefon ağı veya SMS sağlayıcısı yok.

### A/B deneyi SMS’in etkisini kanıtladı mı?
Hayır. Sistem grupları ve sonuç özetini destekleyen yapıyı içeriyor. Simülasyondaki SMS etkileri varsayımsal; gerçek etki ölçülmüş değil.

### Kontrol grafiği ne gösteriyor?
Günlük gelmeme oranını izler. Klasik p grafiğinde 27 günün 9’u sınırların dışında, çünkü günler birbirinden binom modelinin beklediğinden daha çok ayrılıyor. Laney p′ grafiği bu farkı sınırlara katar ve hiçbir gün dışarıda kalmaz. İki grafikte de oran mayıs sonunda düşüyor.

### Ekrandaki yorumlar nasıl oluşuyor?
Program hazır cümlelerden sonuca uyanı seçer ve sayıları yerine yazar. Aynı sonuç her zaman aynı yorumu verir. Programda dil modeli yoktur, bu yüzden internet bağlantısı da gerekmez.

### Sonuçlar literatürle uyumlu mu?
Mesai aşımı dışında evet. Daggy ve arkadaşlarının (2010) simülasyonunda da görülen hasta, bekleme ve kullanım artıyor, boş zaman azalıyor. Mesai aşımı orada azalıyor, bizde 2,23’ten 5,79 dakikaya çıkıyor. Olası neden: O yöntem bütün planı baştan kuruyor ve mesai aşımını maliyet sayıyor; bizim kuralımız normal plana yalnızca hasta ekliyor. Klinikler farklı olduğu için değerler doğrudan karşılaştırılmaz.

### Simülasyon doğrulaması kliniği doğruluyor mu?
Tek başına hayır. Elle hesaplanabilir örneklerde mekanik kuralları kontrol ediyor. Danışman senaryoya yüz geçerliği verdi; gerçek klinik davranışı için yerel ölçüm gerekir.

### Model geleceği gördü mü?
Ana model test ayrımı tarih sırasına göre. Hasta geçmişi rezervasyondan önceki kayıtları sayar. Ancak simülasyon risk havuzunun round-robin gün katlamasında bazı erken gün tahminleri için sonraki günlerin eğitimde bulunduğu görüldü. Earlier-days-only kontrolünde AUC 0,731’den 0,729’a; simülasyon farkları çok az değişmiş. Bu sınırlama raporda açıklanıyor.

### Hasta kendi risk puanını görüyor mu?
Hayır. Risk puanı hasta ekranında gösterilmez; iç karar akışında ve servis kayıtlarında kullanılır.

### Gerçek klinikte kullanıma hazır mı?
Prototip ve deney altyapısı var. Yerel doğrulama, kurum onayı, entegrasyon ve güvenlik çalışmaları olmadan gerçek klinikte kullanıma hazır iddiası yapmıyoruz.

---

## 16. Sunumda yanlış söylememek gerekenler

| Yanlış ifade | Doğru ifade |
|---|---|
| “Model %72,9 doğrulukla tahmin ediyor.” | “Test ROC-AUC 0,729; doğruluk ölçüsü değil.” |
| “Overbooking beklemeyi azalttı.” | “Bekleme ortalaması +3,88 dk arttı. Boş zaman düştü.” |
| “Kimse 60 dakikadan fazla beklemiyor.” | “Dört saatlik 3000 oturumda 60 dakikayı aşan olmadı (en uzun 50,42 dk). Tam günde hastaların %0,037’si aştı (en uzun 89,8 dk).” |
| “SMS no-show oranını düşürdü.” | “Gerçek SMS yok; etki senaryosu varsayımsal.” |
| “Bu Türkiye’deki kliniği temsil ediyor.” | “Yerel veriyle doğrulanmamış senaryo.” |
| “Randevu saatleri Kaggle’dan.” | “Veride saat yok; saatler sentetik.” |
| “20/25 ile 40/50 aynı deney.” | “Biri dört saatlik analitik sonuç, biri tam gün etkileşimli varsayılan senaryo.” |
| “Öncelik sırası mevzuatça onaylı.” | “Ekip girdisi; kurum/mevzuat onayı ayrıca gerekir.” |
| “Yönetim KPI’ı gerçek bekleme sensörü.” | “Kayıtlı katılım ve varsayılan süreyle günü yeniden oynatıyor.” |
| “Ortalama 15’in altındaysa herkes 15’in altında.” | “Ortalama, tekil uzun beklemeleri göstermez.” |

### Eski sonuç sayıları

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

14 Aralık 2026 güncellemesi (danışmanın 9 Aralık cevapları, #101): bekleme hedefi tüm hastaların ortalaması için 15 dakikanın altıdır; tek bir hasta 15 dakikadan uzun bekleyebilir, ancak 60 dakikayı aşmamalıdır. Günlük overbook sınırı yoktur; slot başına en fazla 2 hasta alınır. Öğle arasında aktif muayene tamamlanır ve 12.00’de bekleyen hastalar da görülür; hekim ardından molaya çıkar ve 13.00’te döner. Proje yöneticisinin aynı günkü kararıyla bir muayene en fazla 15 dakika sürer. Simülasyon bu iki bekleme ölçütünü ayrı gösterir; 60 dakika aşılırsa sonuç ölçüt ihlali olarak raporlanır.

16 Aralık 2026 güncellemesi (danışman onaylı kararlar):

1. Ardışık slotlar overbook edilmez.
2. Art arda üç slotun riskleri toplamı %75’i geçiyorsa birinde ek randevu olmaz. Birinci karar bunu zaten sağlar.
3. Öğle arasından hemen önceki slota ek randevu verilmez.
4. Günün son üç slotunda (38, 39, 40) en fazla bir overbook olur.
5. Bir slotta iki hasta varsa simülasyon slot kaymasını gösterir.
6. Simülasyon kaymayı izler ve istatistiğini verir.
7. Muayene süresi 5–15 dakika arasında kesilmiş normal dağılımdan çekilir; ortalaması 10,7 dakikadır.

Bu kararlar, her bloğun son üç slotunu kapatan 15 Aralık 2026 tarihli kuralın ve önceki süre dağılımının yerine geçti. Eski deney sonuçları önceki kurallara ve önceki süre dağılımına aittir.

Proje yöneticisinin 15–22 Aralık 2026 kararları (sonuçların gösterimi):

1. Kontrol grafiği dersteki klasik p grafiğiyle açılır; Laney p′ ikinci düğmededir (#115).
2. Şablon bir karardır. Sonuç sayfaları kararlaştırılan şablonu işaretler, kazanan seçmez (#120).
3. 60 dakikayı aşan beklemeler raporlanır ve açıklanır; onlar için yeni kural eklenmez (#115).
4. Programda dil modeli yoktur. Ekran, sonuçları hazır cümlelerle yorumlar.

23 Aralık 2026 güncellemesi: Danışman onayı bekleyen ayar kalmadı. Şu dört ayar projedeki hâliyle kesindir:

1. **Kalibrasyon sınırları:** ECE en fazla 2 puan ve eğim 0,8–1,2 arasındaysa uygun. ECE 5 puanı aşarsa yeniden kalibrasyon acil, diğer durumlarda önerilir.
2. **Şablon:** 12 dakikalık slotlar; dört saatte 20 slot ve 25 istek, tam günde 40 slot ve 50 istek.
3. **Tur sayısı:** Önce 5 pilot tur, sonra simülasyon gürültüsü veri belirsizliğinin %10’unu aşmayacak kadar tur (varsayılan ayarda 14).
4. **Ek randevuların yeri:** Önce her slotun ilk yeri dolar. Artan istekler slot kurallarına uyarak sırayla oturumun ilk ve ikinci yarısına, tam günde sabaha ve öğleden sonraya yazılır.

### Paylaşılan IEN iş listesiyle kaynakta görünen durum

Takım duyurusundaki #79, #80 ve #81 işleri 2 Aralık 2026'da PR #87 ile kapatıldı. GitHub'daki güncel durumlar bu güncellemede kontrol edildi.

- **#79 simülasyon doğrulaması ve talep varsayımı:** Varsayılan tam gün ekranı 50 istek / 40 slot gösteriyor; elle hesaplanabilir kontroller `simulation-validation.md` içinde. Danışman yüz geçerliği 6 Aralık 2026'da alındı. Bu geri bildirim yerel ölçüm veya istatistiksel klinik doğrulama değildir.
- **#81 seans parametrelerinin akademik dayanağı:** Kaynak değerlendirmesi karar/KPI belgelerinde yer alıyor. Danışman 6 Aralık’ta o tarihteki dağılımı uygun buldu, güncel 5–15 dakika sınırını ve 10,7 dakika ortalamasını 16 Aralık 2026’da onayladı. Kesilme öncesi 4,64 dakika standart sapma kaynak temelli bir varsayımdır. Yerel kliniğe istatistiksel uyum doğrulanmadı.
- **#80 simülasyon ve model testleri:** Simülasyon ve ML testleri `simulation/tests/` ve `ml/tests/` altındadır. CI, `pytest simulation` ve `pytest ml` komutlarını çalıştırır. `pytest ml` adımı 2 Aralık 2026'dan beri (`b33f050`) CI içindedir.

---

## 18. Sunum öncesi kontrol

- [ ] Sunumu süre tutarak prova ettim; canlı gösterimle birlikte 10 dakikaya sığıyor.
- [ ] Veri kaynağını Vitória, Brezilya, 2016 diye tanımladım.
- [ ] AUC’yi accuracy diye söylemedim.
- [ ] 20/25 analitik koşulu ile 40/50 tam gün varsayılanını ayırdım.
- [ ] Beklemenin arttığını açıkça söyledim.
- [ ] Ortalama ile tekil bekleme dağılımını ayırdım.
- [ ] Slot kaymasının iki hastanın geldiği bir slotta ve gün sonu satırında nasıl göründüğünü biliyorum.
- [ ] Ortalama hedefin <15 dakika, tekil bekleme tavanının 60 dakika olduğunu söyledim.
- [ ] Tam günde 60 dakikayı aşan hastaların sayısını ve nedenini söyledim.
- [ ] 15 dakikanın evrensel standart olmadığını söyledim.
- [ ] Gerçek SMS gönderilmediğini belirttim.
- [ ] Sentetik saatlerin tarihsel veriyi değiştirmediğini anlattım.
- [ ] Öncelik listesini mevzuat onayı gibi sunmadım.
- [ ] Yerel doğrulama açığını anlattım.
- [ ] Sunum bilgisayarını aşağıdaki adımlarla en geç bir gün önce hazırladım.
- [ ] Web uygulamasının ve yönetim panelinin bütün sayfaları dolu, simülasyon ekranı açılıyor.
- [ ] 12.00’deki aktif muayene ve bekleyen hastalar bitmeden hekim molaya çıkmıyor; 13.00’te dönüyor ve öğleden sonra slotları 13.00’te başlıyor.
- [ ] Acil vaka sorulursa 6 Haziran 2016’da 08.16 sentetik olayını, kesintiyi ve devam akışını gösterebiliyorum.
- [ ] Gösterilecek tarih, kural ve risk kaynağı belli.
- [ ] Replikasyon testini göstereceksem önceden çalıştırdım.
- [ ] Canlı sistem takılırsa slaytlardaki ekran görüntüleri ve sonuç tablosu hazır.
- [ ] Ekranda secret veya özel veri yok.

### Sunum bilgisayarını hazırlama

Kurulum internet bağlantısı ister. Komutların tamamı [README](../README.md#getting-started) içindedir.

1. Docker Desktop’ı açın. Yeni bilgisayarda repoyu klonlayın, daha önce kurulmuş bilgisayarda `git pull` yapın. Ardından `docker compose up --build -d` çalıştırın.
2. `docker compose exec web-backend python -m web_backend.seed` komutunu eski kurulumda da çalıştırın. Hesaplar ve alınmış randevular değişmez. Sayfalar yaklaşık iki dakika içinde dolar.
3. Yönetici hesabını oluşturun. `.env` dosyasına `INTERNAL_API_TOKEN` değerini yazıp `docker compose up -d` çalıştırın; bu değer yoksa Hastalar ve Departman sayfaları kapalı kalır.
4. Simülasyon için Python 3.12 veya üstü gerekir: `pip install -r simulation/requirements.txt -e db`, ardından `python simulation/app.py`. Sondaki `-e db` veritabanı paketini kurar; günün planını veritabanına kaydeden düğme onsuz çalışmaz.

Sunum günü Docker Desktop’ı açıp `docker compose up -d` çalıştırmak yeterlidir; internet gerekmez. Aradaki günler bir iki dakika içinde kendiliğinden dolar.

Birim hafta sonu ve resmî tatilde kapalıdır; bu günler, örneğin 1 Ocak, takvimde boş görünür.

README’deki docker compose down -v komutu yerel veritabanı volume’unu siler. Demo ortamını sıfırlamak için gerekebilir; normal açılış adımı değildir. Etkisini bilmeden çalıştırmayın.

---

## 19. Sunum sırasında açılacak kaynaklar

| Konu | Kaynak |
|---|---|
| Kapsam, teknoloji, kurulum | [README.md](../README.md) |
| Model özellikleri ve SMS dışlama nedeni | [features.md](features.md) |
| Ekip kararları | [decision-list.md](decision-list.md), [decisions.json](decisions.json) |
| Model metrikleri ve eşik | [model-comparison.md](model-comparison.md) |
| Olasılıkların gerçekleşenle uyumu | [calibration-check.md](calibration-check.md) |
| Ana simülasyon sonuçları | [results-summary.md](results-summary.md), [experiment-results.md](experiment-results.md) |
| Tekil bekleme dağılımı ve 60 dakika sınırı | [waiting-time-distribution.md](waiting-time-distribution.md) |
| Güven aralıkları, tur sayısı ve kontrol grafiği | [statistics.md](formulas/statistics.md), [probability.md](formulas/probability.md), [quality-control.md](formulas/quality-control.md) |
| Mekanik doğrulama ve yüz geçerliği | [simulation-validation.md](simulation-validation.md) |
| Zaman sızıntısı kontrolü | [temporal-leakage-check.md](temporal-leakage-check.md) |
| KPI | [kpi-definitions.md](kpi-definitions.md) |
| API ve ortak DB | [api-contract.md](api-contract.md) |
| Model eğitimi | [ml/evaluate_models.py](../ml/evaluate_models.py) |
| Simülasyon motoru/ekranı | [simulation/clinic_sim.py](../simulation/clinic_sim.py), [simulation/app.py](../simulation/app.py) |
| Kurulum ve ekranların tek tek açıklaması (İngilizce) | [user-manual.pdf](user-manual.pdf) |
| Projenin tek sayfalık özeti (İngilizce) | [project-poster.pdf](project-poster.pdf) |
| Web randevu akışı | [appointments.py](../web/backend/web_backend/appointments.py) |
| Overbooking kuralı | [rules.py](../overbooking-service/overbooking_service/rules.py) |

## Son ezber cümlesi

> **“Model olasılık tahmin eder; kural bunu sınırlı bir randevu kararına dönüştürür; simülasyon kararın kapasite ve bekleme üzerindeki varsayımsal etkisini ölçer. Sonuçlarımız yerel klinik ölçümü değil, açık deney koşullarının sonucudur.”**
