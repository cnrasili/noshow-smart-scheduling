"""Rule-based interpretation of the simulation screen.

Every rule picks a ready Turkish sentence by the result and fills in the numbers of the run, so the
same result always gives the same text. The limits and the decided setting come from docs/decisions.json.
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal
from itertools import groupby

CONFIDENCE = (99, 95, 90, 80)  # choices of the statistics card's significance list
MONTHS = "Ocak Şubat Mart Nisan Mayıs Haziran Temmuz Ağustos Eylül Ekim Kasım Aralık".split()
SOURCES = {  # names on the screen
    "rf": "Rastgele orman",
    "lr": "Lojistik regresyon",
    "r1": "Kural R1: hasta geçmişi",
    "r2": "Kural R2: cinsiyet",
    "r3": "Kural R3: yaş grubu",
    "r4": "Kural R4: birleşik kurallar",
    "paper": "Makale yöntemi (dengelenmiş sınıflandırıcı)",
}
LEAD_TIME_SOURCES = ("rf", "lr", "paper")  # risk estimates that use the booking lead time
RULES = {"threshold": "eşik", "cost": "maliyet", "ev": "havayolu"}
METRICS = {  # name, decimals and unit of a KPI per room and day
    "seen": ("görülen hasta", 1, ""),
    "idle": ("boş oda süresi", 0, " dakika"),
    "mean_wait": ("ortalama bekleme", 1, " dakika"),
    "overtime": ("mesai aşımı", 1, " dakika"),
}

TEXT = {
    # what was simulated
    "demand_over": "Varsayım: her odaya günde {req} randevu isteği geliyor. Oda başına {cap} slot olduğu için, ek randevu verilmezse {gap} isteğe yer kalmaz.",
    "demand_fits": "Varsayım: her odaya günde {req} randevu isteği geliyor. Oda başına {cap} slot olduğu için herkese yer var, ek randevuya gerek yok.",
    "demand_day": "Seçilen günde yalnızca {n} randevu var. Oda başına {cap} slot olduğu için herkese yer var, ek randevuya gerek yok.",
    "decided": "Bu, projede karar verilen ayar.",
    "not_decided": "Bu ayar karşılaştırma için. Projede karar verilen ayar: rastgele orman, eşik {thr}, {slots} slot × {len} dakika, slotta en çok {cap} hasta.",
    "assumptions": "Varsayımlar projedekinden farklı: {list}.",
    # risk estimate
    "auc": "AUC {auc}: gelmeyen bir hastaya, gelen bir hastadan {share} olasılıkla daha yüksek risk verilmiş. Rastgele tahminde bu %50 olurdu.",
    "auc_chance": "AUC {auc}: bu kaynak, gelmeyen hastayı gelenden ayırmada rastgele tahminden daha iyi değil.",
    "level_same": "Ortalama tahmin ile gerçek gelmeme oranı aynı: {rate}.",
    "level_ok": "Ortalama tahmin {pred}, gerçek gelmeme oranı {rate}. Aradaki fark istatistiksel olarak anlamlı değil.",
    "level_off": "Ortalama tahmin {pred}, gerçek gelmeme oranı {rate}: gelmeme olduğundan {dir} tahmin ediliyor.",
    "level_off_rule": "Bu yüzden kural gereğinden {dir} ek randevu verebilir.",
    "flagged": "Riski {thr} veya daha yüksek olan randevuların payı {share}. Kural, ikinci hastayı yalnızca böyle bir hastanın yanına yazar.",
    "flagged_none": "En yüksek risk {max}, bu yüzden {thr} eşiğine ulaşan randevu yok. Kural ek randevu veremez.",
    "cost_rule": "r = {r} iken maliyet kuralı, gelmeme riski {thr} üstünde olan hastanın yanına ikinci hasta yazar. Yani {thr} eşikli bir kural gibi çalışır.",
    "ev_rule": "Havayolu kuralı riske göre ayrım yapmaz: gelmeme riski sıfırdan büyük olan her hastanın yanına ikinci hasta yazabilir. Onu yalnızca slot kuralları sınırlar.",
    "max_risk": "Modele göre en riskli hastanın bile gelme olasılığı {come}. Bu yüzden ek randevu verilen slota iki hasta birden gelebilir.",
    "risk_unused": "Kural seçili olmadığı için bu tahminler sonucu etkilemiyor.",
    # result: headline
    "v_none": "Kural seçili değil, bu yüzden iki sonuç aynı. Etkisini görmek için ayarlardan bir kural seçin.",
    "v_fits": "Kural hiç ek randevu vermedi, çünkü herkese yer vardı. Sonuç kuralsız durumla aynı.",
    "v_cap": "Slotta en çok 1 hasta seçildiği için kural ek randevu veremedi. Sonuç kuralsız durumla aynı.",
    "v_noone": "Kural hiç ek randevu vermedi, çünkü koşulunu sağlayan slot yoktu. Sonuç kuralsız durumla aynı.",
    "v_blocked": "Kural hiç ek randevu vermedi, çünkü {why} ikinci hastaya izin vermedi. Sonuç kuralsız durumla aynı.",
    "v_good": "{who} daha çok hasta görüldü ve iki bekleme sınırı da korundu.",
    "v_long": "{who} daha çok hasta görüldü ve ortalama bekleme sınırın altında kaldı, ama {n} hasta {lim} dakikadan uzun bekledi.",
    "v_long_same": "{who} daha çok hasta görüldü ve ortalama bekleme sınırın altında kaldı. {lim} dakikadan uzun bekleyen hasta sayısı da artmadı.",
    "v_mean": "{who} daha çok hasta görüldü, ama ortalama bekleme {lim} dakikalık sınırı aştı. Bu ayar projenin bekleme koşulunu sağlamıyor.",
    "v_fewer": "{who} daha az hasta görüldü: kapasite artmadı, azaldı.",
    "v_equal": "{who} görülen hasta sayısı değişmedi.",
    # result: main lines
    "other_template": "Fark yalnızca kuraldan gelmiyor, şablon da farklı: kuralsız durumda {bs} slot × {bl} dakika, bu ayarda {ks} slot × {kl} dakika var.",
    "only_template": "Fark şablondan geliyor: kuralsız durumda {bs} slot × {bl} dakika, bu ayarda {ks} slot × {kl} dakika var.",
    "buffer_rule": "Bu ayarda {n}. slot boş bırakılıyor; fark hem kuraldan hem bu boş slottan geliyor.",
    "buffer_only": "Fark, boş bırakılan {n}. slottan geliyor.",
    "gain_more": "{who} {period} {n} hasta daha görüldü ({p} artış).",
    "gain_fewer": "{who} {period} {n} hasta daha az görüldü ({p} azalış).",
    "placed_all": "Kuralsız durumda yer bulamayan {b} isteğin hepsine yer açıldı.",
    "placed_part": "Kuralsız durumda yer bulamayan {b} istekten {n} tanesine yer açıldı.",
    "placed_less": "Yer bulamayan istek sayısı {b} iken {k} oldu, çünkü bu şablonda daha az yer var.",
    "idle": "Odalar {b} saat yerine {k} saat boş kaldı ({p} {dir}).",
    "idle_same": "Odaların boş kaldığı süre değişmedi ({k} saat).",
    "wait_up_ok": "Ortalama bekleme {b} dakikadan {k} dakikaya çıktı, {lim} dakikalık sınırın altında.",
    "wait_up_over": "Ortalama bekleme {b} dakikadan {k} dakikaya çıktı ve {lim} dakikalık sınırı aştı.",
    "wait_down": "Ortalama bekleme {b} dakikadan {k} dakikaya indi.",
    "wait_same": "Ortalama bekleme değişmedi ({k} dakika).",
    "long_none": "{lim} dakikadan uzun bekleyen hasta yok. En uzun bekleme {m} dakika.",
    "long_gone": "{lim} dakikadan uzun bekleyen hasta kalmadı (kuralsız {nb}). En uzun bekleme {m} dakika.",
    "long_new": "Görülen {seen} hastadan {n} tanesi{p} {lim} dakikadan uzun bekledi; kuralsız durumda böyle hasta yoktu. En uzun bekleme {m} dakika.",
    "long_both": "Görülen {seen} hastadan {n} tanesi{p} {lim} dakikadan uzun bekledi; kuralsız durumda bu sayı {nb}. En uzun bekleme {m} dakika.",
    "ot": "Mesai aşımı {b} saatten {k} saate {dir}.",
    "ot_same": "Mesai aşımı değişmedi ({k} saat).",
    "ot_none": "Mesai aşımı yok.",
    "per_room": "Bir oda için bu, günde {bm} dakika yerine {km} dakika demek.",
    "one_day": "Bu yalnızca bir günün sonucu. Genel sonuç için gün olarak “27 günün hepsi” seçin.",
    # result: details
    "long_why_noon": "Uzun beklemenin nedeni öğle arası: sabahki randevusuna 12:00'den sonra gelen hasta 13:00'ü bekledi.",
    "long_why_queue": "Uzun beklemenin nedeni birikme: önceki slotlardan kalan hastalar sırayı geciktirdi.",
    "long_why_both": "Uzun bekleyen {n} hasta, sabahki randevusuna 12:00'den sonra geldiği için 13:00'ü bekledi. Öbür {rest} hastada neden birikme: önceki slotlardan kalan hastalar sırayı geciktirdi.",
    "extra_split": "Ek randevu alan {n} hastadan {parts}.",
    "extra_filled": "{x} tanesi gelmeyen hastanın yerini doldurdu",
    "extra_shared": "{x} tanesi slotu başka bir hastayla paylaştı",
    "extra_unseen": "{x} tanesi muayene olmadı",
    "extra_morning": "Sabah slotlarına düşen ek randevuların payı {p}. İlk slotlara en erken randevu alanlar yazılıyor ve onların gelmeme riski daha yüksek.",
    "rest_why": "Yer bulamayan {n} istek kaldı, çünkü öbür slotlarda {why} ikinci hastaya izin vermedi.",
    "offset": "Bu ayarda ikinci hasta slot başından {m} dakika sonraya çağrılıyor. İki hasta da gelirse ikincinin beklemesi en çok bu kadar kısalır.",
    "cost_per_patient": "Hastaların toplam beklemesi {b} saatten {k} saate çıktı. Görülen her ek hastaya karşılık {m} dakika ek bekleme oluştu.",
    "shift": "Önceki hastalar yüzünden kayan slot sayısı {b} iken {k} oldu. Ortalama kayma {bm} dakikadan {km} dakikaya {dir}, en uzunu {mx} dakika.",
    "shift_same": "Ortalama slot kayması değişmedi ({km} dakika).",
    "delay": "Muayeneler, randevu saatinden ortalama {b} dakika yerine {k} dakika sonra başladı. Hastanın kendi geç gelişi de buna dahil.",
    "noshow_up": "Gelmeyen hasta sayısı {b} iken {k} oldu. Kural hastaların gelip gelmemesini değiştirmiyor; daha çok hastaya randevu verildiği için sayı arttı.",
    "late": "Randevusuna {g} dakikadan fazla geç kalan {k} hasta görülmedi (kuralsız {b}).",
    "occupancy": "Oda doluluğu {b} iken {k} oldu.",
    # day by day
    "days_some": "{g} günün {n} tanesinde {who} daha çok hasta görüldü.",
    "days_none": "Hiçbir günde {who} daha çok hasta görülmedi.",
    "days_fewer": "Daha az hasta görülen gün sayısı: {n}.",
    "days_equal": "Sonucun değişmediği gün: {d} ({n} randevu). O gün herkese yer vardı.",
    "days_equal_n": "Sonucun değişmediği gün sayısı: {n}.",
    "days_range": "En büyük artış {hi} günü ({hp}), en küçük artış {lo} günü ({lp}).",
    "days_wait_ok": "Ortalama bekleme hiçbir günde {lim} dakikaya ulaşmadı. En yüksek gün {d}: {w} dakika.",
    "days_wait_over": "Ortalama bekleme {n} günde {lim} dakikalık sınırı aştı. En yüksek gün {d}: {w} dakika.",
    "days_long": "{lim} dakikadan uzun bekleyen hasta {k} günde var (kuralsız {b} günde).",
    # day view: end of the day in one room
    "rm_top": "Bu, o gün hastaların toplam en çok beklediği oda. Bütün odalarda ortalama bekleme {avg} dakika.",
    "rm_avg": "O gün bütün odalarda ortalama bekleme {avg} dakika.",
    "rm_seen": "Bu odada {n} hasta görüldü.",
    "rm_seen_diff": "Bu odada {who} {n} hasta görüldü, {other} {m} hasta görülürdü.",
    "rm_seen_same": "Bu odada {who} da kuralsız da {n} hasta görüldü.",
    "rm_extra": "Kural {n} ek randevu verdi: {parts}.",
    "rm_extra_filled": "{x} hasta gelmeyenin yerini doldurdu",
    "rm_extra_shared": "{x} hasta slotu başka bir hastayla paylaştı",
    "rm_extra_unseen": "{x} hasta muayene olmadı",
    "rm_fits": "Bu odada ek randevu yok, çünkü herkese yer vardı.",
    "rm_noone": "Bu odada ek randevu yok, çünkü kuralın koşulunu sağlayan slot yoktu.",
    "rm_blocked": "Bu odada ek randevu yok, çünkü {why} ikinci hastaya izin vermedi.",
    "rm_no_wait": "Hiçbir hasta beklemedi.",
    "rm_wait": "Hastalar ortalama {w} dakika bekledi, {lim} dakikalık sınırın {where}.",
    "rm_long_ok": "En uzun bekleyen hasta {m} dakika bekledi, {lim} dakikalık üst sınır aşılmadı.",
    "rm_long_over": "En uzun bekleyen hasta {m} dakika bekledi, {lim} dakikalık üst sınırı {n} hasta aştı.",
    "rm_idle": "Oda gün boyunca {i} dakika boş kaldı.",
    "rm_ot": "Son muayene, mesai bitiminden ({t}) {o} dakika sonra bitti.",
    "rm_ot_none": "Muayeneler mesai bitmeden ({t}) tamamlandı.",
    "rm_lunch_late": "12:00 olduğunda içeride ya da sırada olan hastalar önce görüldü, öğle arası {l} dakika geç başladı.",
    "rm_lunch_none": "Sabah hastaları 13:00 olmadan bitmediği için öğle arası yapılamadı.",
    "rm_emergency_cut": "Saat {t}: örnek acil vaka geldi. Süren muayene durdu, acil hasta {d} dakika görüldü, sonra muayene kaldığı yerden devam etti.",
    "rm_emergency": "Saat {t}: örnek acil vaka geldi ve hemen görüldü ({d} dakika). O sırada süren muayene yoktu.",
    # statistics card
    "ci_ok": "Gerçek oran ile tahmin arasındaki fark {m} puan. {conf} güven aralığı ({lo} … {hi}) sıfırı içeriyor: seçili kaynak ortalamada doğru.",
    "ci_off": "Gerçek oran ile tahmin arasındaki fark {m} puan. {conf} güven aralığı ({lo} … {hi}) sıfırı içermiyor: seçili kaynak gelmemeyi ortalamada {dir} tahmin ediyor.",
    "ci_other_blind": "Ortalamada doğru olmak tek başına yetmez: “{name}” kaynağı da ortalamada doğru, ama gelmeyen hastayı gelenden ayıramıyor (AUC {auc}).",
    "ci_other_weak": "Ortalamada doğru olmak tek başına yetmez: “{name}” kaynağı da ortalamada doğru, ama gelmeyen hastayı gelenden daha zayıf ayırıyor (AUC {auc}).",
    "dist_split": "Gelmeyenlere verilen ortalama risk {n}, gelenlere verilen {s}: model gelmeyenleri daha riskli görüyor.",
    "dist_same": "Gelenlere ve gelmeyenlere aynı ortalama risk verilmiş ({s}): bu kaynak ikisini ayıramıyor.",
    "dist_range": "Tahminlerin ortadaki {conf} bölümü {lo} ile {hi} arasında.",
    # prediction error of the random forest
    "err_ok": "{g} günün toplamında model gelmeme oranını doğru tahmin ediyor: ortalama hata {m} puan ve {conf} güven aralığı sıfırı içeriyor.",
    "err_off": "{g} günün toplamında model gelmeyenleri {dir} tahmin ediyor: ortalama hata {m} puan ve {conf} güven aralığı sıfırı içermiyor.",
    "err_days_both": "Gün gün bakınca model {u} günde gelmeyenleri az, {o} günde fazla tahmin etmiş. Toplamda bu hatalar birbirini götürüyor.",
    "err_day_ok": "{d}: tahmin ile gerçek arasındaki fark istatistiksel olarak anlamlı değil (ortalama hata {m} puan, güven aralığı sıfırı içeriyor).",
    "err_day_off": "{d}: {n} randevuda gelmeyen sayısı, modelin beklediğinden yaklaşık {k} kişi {dir} (ortalama hata {m} puan).",
    # control chart of the daily no-show rate
    "cc_classic_out": "Klasik sınırlara göre {n} gün sınır dışında: {u} gün üstte, {d} gün altta.",
    "cc_laney_in": "Günler arasındaki olağan oynama hesaba katılınca (Laney p′) sınır dışında gün kalmıyor. Yani hiçbir gün tek başına olağan dışı değil.",
    "cc_sigma": "σz {z}: oranın günden güne oynaması, yalnızca şansla beklenenin {z} katı.",
    "cc_shift": "Gelmeme oranı {a} arasında hep ortalamanın {sa}, {b} arasında hep {sb}: oran dönem içinde {dir}.",
    "cc_followup": "Oran zamanla değiştiği için modelin tahminleri düzenli olarak yeniden kontrol edilmeli.",
    # rule effect
    "ef_none": "Kural seçili değil; üç kural karşılaştırma için gösteriliyor.",
    "ef_good": "{rule}yla bir odada günde ortalama {n} hasta daha görülüyor ({nr}), oda {i} dakika daha az boş kalıyor ({ir}).",
    "ef_cost": "Karşılığında ortalama bekleme {w} dakika ({wr}) ve mesai aşımı {o} dakika ({or_}) artıyor.",
    "ef_cost_wait": "Karşılığında ortalama bekleme {w} dakika artıyor ({wr}).",
    "ef_other": "{rule}yla bir odada günlük ortalama fark: {list}.",
    "ef_zero": "Bu ayarda {rule} hiçbir ölçütü değiştirmiyor.",
    "ef_tiny": "Bu ayarda {rule} sonucu neredeyse hiç değiştirmiyor: bir odada günde ortalama fark {n} hasta.",
    "sig_all": "Parantez içindeki {conf} güven aralıklarının hiçbiri sıfırı içermiyor: farklar istatistiksel olarak anlamlı.",
    "sig_same": "Hiç değişmeyen ölçüt: {names}.",
    "sig_not": "Güven aralığı sıfırı içerdiği için istatistiksel olarak anlamlı olmayan fark: {names}.",
    "ef_three": "Üç kural aynı {reps} oda gününde denendi. Görülen hasta farkı: {seen}. Ortalama bekleme farkı (dakika): {wait}.",
    "ef_tradeoff": "Daha çok hasta gördüren kural, hastaları daha çok bekletiyor.",
    "ef_best": "En çok hastayı {a}, en uzun beklemeyi {b} getiriyor.",
    "ef_limit_ok": "Üç kuralda da ortalama bekleme {lim} dakikalık sınırın altında.",
    "ef_limit_over": "Ortalama beklemesi {lim} dakikalık sınırı aşan kural: {names}.",
    "ef_source": "Bu grafik rastgele kurulan {reps} oda gününü, “Tüm odalar ve sonuçlar” sekmesi ise bütün randevuları kullanır. Sayılar bu yüzden birebir aynı değildir.",
    # calibration check
    "cal_some": "Randevular riske göre {g} gruba ayrıldı. Grupların {n} tanesinde tahmin, gerçek oranın {conf} güven aralığının içinde.",
    "cal_no_group": "Randevular riske göre {g} gruba ayrıldı. Hiçbirinde tahmin, gerçek oranın {conf} güven aralığının içinde değil.",
    "cal_worst": "En büyük fark {i}. grupta: tahmin {p}, gerçek {o}.",
    "cal_threshold": "Ek randevu kararı {thr} eşiğinde veriliyor; bu eşik {i}. gruba düşüyor. Orada tahmin {p}, gerçek {o}.",
    "cal_slope_in": "Eğim {s} (ideal 1), projenin {lo}–{hi} sınırları içinde: tahminler ne gereğinden uçta ne de ortalamaya fazla yakın.",
    "cal_brier": "Brier skoru {b}. Herkese aynı {rate} riskini veren bir tahmin {ref} alırdı; düşük olan daha iyi.",
    "cal_compare": "Ortalama kalibrasyon hatası rastgele ormanda {rf} puan, lojistik regresyonda {lr} puan: {best} daha iyi kalibre.",
    # replication test
    "rep_zero": "Kural seçili değil, bu yüzden bütün farklar sıfır.",
    "rep_pilot": "{k} pilot turda görülen hasta farkı {lo} ile {hi} arasında kaldı. Turlar arasındaki bu oynama yalnızca simülasyonun rastgeleliğinden geliyor.",
    "rep_pilot_same": "{k} pilot turun hepsinde görülen hasta farkı {d} çıktı.",
    "rep_need": "Simülasyondan gelen belirsizliğin, veriden gelen belirsizliğin en çok {g} kadarı olması için {n} tur gerekiyor. En çok turu isteyen ölçüt: {m}.",
    "rep_enough": "Pilot turlar yetiyor, ek tura gerek yok.",
    "rep_capped": "Hesap {n} tur istedi, ama en çok {max} tur çalıştırılır.",
    "rep_more": "Test sırasında yapılan yeni hesapla tur sayısı {a} yerine {b} oldu.",
    "rep_met": "Ölçüt {n} turda sağlandı. Daha çok tur sonucu belirgin değiştirmez; kalan belirsizlik verinin {g} günden oluşmasından geliyor.",
    "rep_not_met": "{n} tur hedeflenen kesinliğe yetmedi. Daha büyük bir γ seçin.",
    "rep_seen": "Bir odada günde ortalama {d} hasta daha {dir} görülüyor ({r}).",
    "rep_idle": "Oda günde {d} dakika daha {dir} boş kalıyor ({r}).",
    "rep_wait_up": "Ortalama bekleme {d} dakika artıyor ({r}) ve {w} dakika oluyor, {lim} dakikalık sınırın {where}.",
    "rep_wait_down": "Ortalama bekleme {d} dakika azalıyor ({r}).",
    "rep_long": "{lim} dakikadan uzun bekleyen hasta sayısı {g} günde ortalama {n}: görülen hastaların {p} kadarı. Kuralsız durumda bu sayı {b}.",
    "rep_long_none": "{lim} dakikadan uzun bekleyen hasta hiçbir turda yok.",
    "rep_long_why": "Bunun nedeni {parts}.",
    "rep_long_queue": "{x} hastada birikme (önceki slotlardan kalan hastalar sırayı geciktiriyor)",
    "rep_long_noon": "{x} hastada öğle arası (sabah randevusuna 12:00'den sonra gelen hasta 13:00'ü bekliyor)",
}


def say(key: str, **values) -> str:
    return TEXT[key].format(**values)


# --------------------------------------------------------------------------- number formats of the screen
def rounded(x: float | Decimal, digits: int) -> Decimal:
    """Half up on the written number, as toLocaleString does on the page.

    A Decimal made from a float keeps the binary value and so rounds as toFixed does.
    """
    value = x if isinstance(x, Decimal) else Decimal(repr(float(x)))
    return value.quantize(Decimal(1).scaleb(-digits), ROUND_HALF_UP)


def num(x: float, digits: int = 0) -> str:
    """Turkish number format: 17.441 and 6,5."""
    value = rounded(x, digits)
    text = f"{abs(value):,.{digits}f}".translate(str.maketrans(",.", ".,"))
    return f"−{text}" if value < 0 else text


def signed(x: float, digits: int) -> str:
    return ("+" if rounded(x, digits) > 0 else "") + num(x, digits)


def pct(x: float, digits: int = 1) -> str:
    return "%" + num(100 * x, digits)


def same(a: float, b: float, digits: int = 1) -> bool:
    """True when both values look the same on the screen."""
    return rounded(a, digits) == rounded(b, digits)


def ratio(part: float, whole: float) -> float:
    return part / whole if whole else 0.0


def share_of(part: float, whole: float) -> str:
    """Multiplied first, as on the page, so that halves round alike."""
    return "%" + num(100 * part / whole if whole else 0, 1)


def day_name(iso_date: str) -> str:
    _, month, day = (int(v) for v in iso_date.split("-"))
    return f"{day} {MONTHS[month - 1]}"


def clock(minute: float) -> str:
    """Time of day of a minute after 08:00."""
    hour, rest = divmod(int(rounded(480 + minute, 0)), 60)
    return f"{hour:02d}:{rest:02d}"


def period(first: str, last: str) -> str:
    """13–24 Mayıs, or 25 Mayıs – 8 Haziran across months."""
    start, end = day_name(first), day_name(last)
    day, month = start.split()
    return f"{day}–{end}" if month == end.split()[1] else f"{start} – {end}"


def decimals(values: list[float], digits: int) -> int:
    """Up to three decimals so that a small value does not look like 0."""
    while digits < 3 and any(v != 0 and same(v, 0, digits) for v in values):
        digits += 1
    return digits


def span(low: float, high: float, digits: int) -> str:
    """Interval on one side of 0, without its sign."""
    return "–".join(num(v, digits) for v in sorted((abs(low), abs(high))))


def listed(names: list[str]) -> str:
    return " ve ".join(filter(None, (", ".join(names[:-1]), names[-1])))


# --------------------------------------------------------------------------- shared rules
def template_kind(run: dict, setting: dict) -> str:
    """How the template differs from the one of the baseline."""
    base = run["baseline_template"]
    if (setting["n_slots"], setting["slot_min"]) != (base["n_slots"], base["slot_min"]):
        return "size"
    return "buffer" if setting["buffer"] else "same"


def subject(run: dict, setting: dict) -> str:
    if template_kind(run, setting) == "same":
        return "Kuralla"
    return "Bu şablonla" if setting["rule"] == "none" else "Bu ayarla"


def lower(text: str) -> str:
    return text[0].lower() + text[1:]


def blockers(rule: dict) -> str:
    """What kept the requests without a place out of the slots, empty when unknown."""
    names = {
        "kuralın koşulu": {"policy"},
        "slot kuralları": {"adjacent", "lunch", "final_three"},
        "şablon": {"template"},
    }
    reasons = set(rule["rejection_reasons"] or {})
    found = [name for name, keys in names.items() if keys & reasons]
    return " ya da ".join(filter(None, (", ".join(found[:-1]), *found[-1:])))


def outcome(plan: dict, prefix: str) -> str:
    """What became of the extra bookings, with the texts of the tab."""
    booked, seen, filled = plan["extra_booked"], plan["extra_seen"], plan["extra_filled"]
    counts = {"filled": filled, "shared": seen - filled, "unseen": booked - seen}
    return ", ".join(say(f"{prefix}_{key}", x=num(n)) for key, n in counts.items() if n)


def average_error(stats: dict, key: str, confidence: int) -> tuple[str, float, float]:
    """Verdict and interval of observed minus predicted, as on the statistics card."""
    source = stats["sources"][key]
    half = stats["critical"][confidence] * source["diff_se"]
    low, high = source["diff_mean"] - half, source["diff_mean"] + half
    return "over" if high < 0 else "under" if low > 0 else "right", low, high


# --------------------------------------------------------------------------- cards of the results tab
def overview(run: dict, setting: dict, decided: dict) -> dict:
    """Sentences for every card; the ones that depend on the confidence level come once per level."""
    main, details = result(run, setting, decided)
    return {
        "setup": setup(run, setting, decided),
        "risk": {level: risk_estimate(run, setting, level) for level in CONFIDENCE},
        "result": main,
        "details": details,
        "statistics": {level: statistics(run, setting, level) for level in CONFIDENCE},
        "days": days(run, setting, decided) if run["days"] > 1 else [],
    }


def setup(run: dict, setting: dict, decided: dict) -> list[str]:
    places = setting["n_slots"] - bool(setting["buffer"])
    requests, booked = setting["requests"], run["baseline"]["appointments"]
    if requests <= places:
        out = [say("demand_fits", req=num(requests), cap=num(places))]
    elif run["baseline"]["sessions"] == 1 and booked <= places:
        out = [say("demand_day", n=num(booked), cap=num(places))]
    else:
        gap = num(requests - places)
        out = [say("demand_over", req=num(requests), cap=num(places), gap=gap)]
    # decisions.json describes a four-hour session, the screen a full day of two
    slots, extra = 2 * decided["n_slots"], 2 * decided["extra_requests"]
    if (
        (setting["risk"], setting["rule"]) == ("rf", decided["rule"])
        and same(setting["threshold"], decided["threshold"], 2)
        and setting["max_per_slot"] == decided["max_per_slot"]
        and (setting["n_slots"], setting["slot_min"]) == (slots, decided["slot_min"])
        and not (setting["buffer"] or setting["offset"] or setting["zone"])
    ):
        out.append(say("decided"))
    else:
        cap, length = decided["max_per_slot"], num(decided["slot_min"])
        thr = pct(decided["threshold"], 0)
        out.append(say("not_decided", thr=thr, slots=slots, len=length, cap=cap))
    assumed = (
        ("günlük istek", "requests", slots + extra, 0, ""),
        ("muayene süresi ortalaması", "service_mean", decided["service_mean_min"], 1, " dakika"),
        ("muayene değişkenliği", "service_cv", decided["service_cv"], 2, ""),
        ("geç kalma sapması", "lateness_sd", decided["lateness_sd_min"], 0, " dakika"),
    )
    changed = [
        f"{name} {num(setting[key], digits)}{unit} (projede {num(value, digits)})"
        for name, key, value, digits, unit in assumed
        if not same(setting[key], value, digits)
    ]
    return [*out, say("assumptions", list=", ".join(changed))] if changed else out


def risk_estimate(run: dict, setting: dict, confidence: int) -> list[str]:
    risk, rule, out = run["risk"], setting["rule"], []
    if risk["auc"] is not None:
        auc = num(risk["auc"], 3)
        useful = rounded(risk["auc"], 3) > Decimal("0.5")
        out.append(
            say("auc", auc=auc, share=pct(risk["auc"])) if useful else say("auc_chance", auc=auc)
        )
    level, _, _ = average_error(run["stats"], setting["risk"], confidence)
    predicted, observed = pct(risk["mean_risk"]), pct(risk["no_show_rate"])
    none_reached = rule == "threshold" and not risk["flagged_share"]
    if level != "right":
        direction = "fazla" if level == "over" else "az"
        out.append(say("level_off", pred=predicted, rate=observed, dir=direction))
        if rule in ("threshold", "cost") and not none_reached:
            out[-1] += " " + say("level_off_rule", dir="çok" if level == "over" else "az")
    elif predicted == observed:
        out.append(say("level_same", rate=observed))
    else:
        out.append(say("level_ok", pred=predicted, rate=observed))
    if rule == "none":
        return [*out, say("risk_unused")]
    if none_reached:
        highest, thr = pct(risk["max_risk"], 0), pct(risk["threshold"], 0)
        return [*out, say("flagged_none", max=highest, thr=thr)]
    if rule == "threshold":
        share, thr = pct(risk["flagged_share"]), pct(risk["threshold"], 0)
        out.append(say("flagged", share=share, thr=thr))
    elif rule == "cost":
        r = setting["r"]
        out.append(say("cost_rule", r=num(r, 1), thr=pct(r / (1 + r))))
    else:
        out.append(say("ev_rule"))
    if level != "over" and rounded(100 * (1 - risk["max_risk"]), 0) > 0:
        out.append(say("max_risk", come=pct(1 - risk["max_risk"], 0)))
    return out


def result(run: dict, setting: dict, decided: dict) -> tuple[list[str], list[str]]:
    """Comparison with the plan without a rule: main lines, headline first, and details."""
    base, rule = run["baseline"], run["rule"]
    kind, who, extra = template_kind(run, setting), subject(run, setting), rule["extra_booked"]
    if kind == "same" and setting["rule"] == "none":
        return [say("v_none")], []
    if kind == "same" and not extra:
        if not base["noslot"]:
            return [say("v_fits")], []
        if setting["max_per_slot"] == 1:
            return [say("v_cap")], []
        why = blockers(rule) if setting["zone"] else ""
        return [say("v_blocked", why=why) if why else say("v_noone")], []
    main = [headline(base, rule, who, decided)]
    if kind == "size":
        old, new = run["baseline_template"], setting
        sizes = {"bs": old["n_slots"], "bl": num(old["slot_min"])}
        sizes |= {"ks": new["n_slots"], "kl": num(new["slot_min"])}
        main.append(say("other_template" if extra else "only_template", **sizes))
    elif kind == "buffer":
        main.append(say("buffer_rule" if extra else "buffer_only", n=setting["buffer"]))
    period = f"{run['days']} günde" if run["days"] > 1 else "o gün"
    main += patient_lines(base, rule, who, period)
    main += time_lines(base, rule, decided)
    if run["days"] == 1:
        main.append(say("one_day"))
    return main, detail_lines(run, setting, decided)


def headline(base: dict, rule: dict, who: str, decided: dict) -> str:
    gain, long = rule["seen"] - base["seen"], rule["long_waits"]
    mean_limit, limit = decided["mean_wait_target_min"], decided["individual_wait_limit_min"]
    if gain <= 0:
        return say("v_fewer" if gain else "v_equal", who=who)
    if rule["wait"] >= mean_limit:
        return say("v_mean", who=who, lim=mean_limit)
    if long > base["long_waits"]:
        return say("v_long", who=who, n=num(long), lim=limit)
    return say("v_long_same", who=who, lim=limit) if long else say("v_good", who=who)


def patient_lines(base: dict, rule: dict, who: str, period: str) -> list[str]:
    out = []
    gain, placed = rule["seen"] - base["seen"], base["noslot"] - rule["noslot"]
    if gain:
        share = share_of(abs(gain), base["seen"])
        key = "gain_more" if gain > 0 else "gain_fewer"
        out.append(say(key, who=who, period=period, n=num(abs(gain)), p=share))
    if placed > 0 and rule["noslot"]:
        out.append(say("placed_part", b=num(base["noslot"]), n=num(placed)))
    elif placed > 0:
        out.append(say("placed_all", b=num(base["noslot"])))
    elif placed < 0:
        out.append(say("placed_less", b=num(base["noslot"]), k=num(rule["noslot"])))
    return out


def time_lines(base: dict, rule: dict, decided: dict) -> list[str]:
    """Idle time, waiting and overtime."""
    out = []
    mean_limit, limit = decided["mean_wait_target_min"], decided["individual_wait_limit_min"]

    def per_room(key: str, digits: int) -> str:
        """Minutes per room and day, empty when both look the same."""
        old, new = (60 * k[key] / k["sessions"] for k in (base, rule))
        if same(old, new, digits):
            return ""
        return " " + say("per_room", bm=num(old, digits), km=num(new, digits))

    old, new = base["idle_h"], rule["idle_h"]
    if same(old, new):
        out.append(say("idle_same", k=num(new, 1)))
    else:
        share, direction = share_of(abs(new - old), old), "azalış" if new < old else "artış"
        line = say("idle", b=num(old, 1), k=num(new, 1), p=share, dir=direction)
        out.append(line + per_room("idle_h", 0))
    old, new = base["wait"], rule["wait"]
    if same(old, new):
        out.append(say("wait_same", k=num(new, 1)))
    elif new < old:
        out.append(say("wait_down", b=num(old, 1), k=num(new, 1)))
    else:
        key = "wait_up_ok" if new < mean_limit else "wait_up_over"
        out.append(say(key, b=num(old, 1), k=num(new, 1), lim=mean_limit))
    old, new, longest = base["long_waits"], rule["long_waits"], num(rule["max_wait"], 1)
    if new:
        share = pct(new / rule["seen"], 2)
        counts = {"seen": num(rule["seen"]), "n": num(new), "nb": num(old)}
        counts["p"] = "" if share == "%0,00" else f" ({share})"
        out.append(say("long_both" if old else "long_new", lim=limit, m=longest, **counts))
    else:
        out.append(say("long_gone" if old else "long_none", lim=limit, m=longest, nb=num(old)))
    old, new = base["ot_h"], rule["ot_h"]
    if same(old, new):
        out.append(say("ot_same" if rounded(new, 1) else "ot_none", k=num(new, 1)))
    else:
        line = say("ot", b=num(old, 1), k=num(new, 1), dir="çıktı" if new > old else "indi")
        out.append(line + per_room("ot_h", 1))
    return out


def detail_lines(run: dict, setting: dict, decided: dict) -> list[str]:
    base, rule, out = run["baseline"], run["rule"], []
    noon, queue = rule["long_waits_noon"], rule["long_waits"] - rule["long_waits_noon"]
    if noon and queue:
        out.append(say("long_why_both", n=num(noon), rest=num(queue)))
    elif noon or queue:
        out.append(say("long_why_noon" if noon else "long_why_queue"))
    if rule["extra_booked"]:
        out += extra_lines(rule, setting)
    gain = rule["seen"] - base["seen"]
    if gain > 0 and rounded(rule["wait_h"], 1) > rounded(base["wait_h"], 1):
        old, new = base["wait_h"], rule["wait_h"]
        each = num(60 * (new - old) / gain)
        out.append(say("cost_per_patient", b=num(old, 1), k=num(new, 1), m=each))
    old, new = base["slot_shift_mean"], rule["slot_shift_mean"]
    if same(old, new):
        out.append(say("shift_same", km=num(new, 1)))
    else:
        slots = {"b": num(base["shifted_slots"]), "k": num(rule["shifted_slots"])}
        means = {"bm": num(old, 1), "km": num(new, 1), "dir": "çıktı" if new > old else "indi"}
        out.append(say("shift", mx=num(rule["slot_shift_max"], 1), **slots, **means))
    old, new = base["delay_mean"], rule["delay_mean"]
    if not same(old, new):
        out.append(say("delay", b=num(old, 1), k=num(new, 1)))
    if rule["noshow"] > base["noshow"]:
        out.append(say("noshow_up", b=num(base["noshow"]), k=num(rule["noshow"])))
    if rule["late_rejected"]:
        grace = decided["arrival_grace_min"]
        late, before = num(rule["late_rejected"]), num(base["late_rejected"])
        out.append(say("late", g=grace, k=late, b=before))
    old, new = base["utilization"], rule["utilization"]
    if not same(100 * old, 100 * new):
        out.append(say("occupancy", b=pct(old), k=pct(new)))
    return out


def extra_lines(rule: dict, setting: dict) -> list[str]:
    """What became of the extra bookings and why some requests are left over."""
    booked = rule["extra_booked"]
    out = [say("extra_split", n=num(booked), parts=outcome(rule, "extra"))]
    if (
        2 * rule["extra_morning"] > booked
        and setting["rule"] != "ev"
        and setting["risk"] in LEAD_TIME_SOURCES
        and not setting["zone"]
    ):
        out.append(say("extra_morning", p=pct(rule["extra_morning"] / booked, 0)))
    why = blockers(rule)
    if rule["noslot"] and why:
        out.append(say("rest_why", n=num(rule["noslot"]), why=why))
    if setting["offset"]:
        out.append(say("offset", m=num(setting["offset"] * setting["slot_min"], 1)))
    return out


def days(run: dict, setting: dict, decided: dict) -> list[str]:
    who = lower(subject(run, setting))
    mean_limit, limit = decided["mean_wait_target_min"], decided["individual_wait_limit_min"]
    per_day = run["per_day"]

    def gain(day: dict) -> int:
        return day["rule"]["seen"] - day["baseline"]["seen"]

    def growth(day: dict) -> float:
        return ratio(gain(day), day["baseline"]["seen"])

    more = sorted((day for day in per_day if gain(day) > 0), key=growth)
    equal = [day for day in per_day if gain(day) == 0]
    fewer = len(per_day) - len(more) - len(equal)
    if len(equal) == len(per_day):
        return []
    total = len(per_day)
    out = [say("days_some", g=total, n=len(more), who=who) if more else say("days_none", who=who)]
    if fewer:
        out.append(say("days_fewer", n=fewer))
    if len(equal) == 1 and not equal[0]["baseline"]["noslot"]:
        name, booked = day_name(equal[0]["iso_date"]), num(equal[0]["baseline"]["appointments"])
        out.append(say("days_equal", d=name, n=booked))
    elif equal:
        out.append(say("days_equal_n", n=len(equal)))
    if len(more) > 1:
        low, high = more[0], more[-1]
        ends = {"hi": day_name(high["iso_date"]), "lo": day_name(low["iso_date"])}
        shares = [share_of(gain(day), day["baseline"]["seen"]) for day in (high, low)]
        out.append(say("days_range", hp=shares[0], lp=shares[1], **ends))
    top = max(per_day, key=lambda day: day["rule"]["wait"])
    over = sum(day["rule"]["wait"] >= mean_limit for day in per_day)
    worst = {"d": day_name(top["iso_date"]), "w": num(top["rule"]["wait"], 1)}
    out.append(say("days_wait_over" if over else "days_wait_ok", n=over, lim=mean_limit, **worst))
    with_long, before = (
        sum(day[plan]["long_waits"] > 0 for day in per_day) for plan in ("rule", "baseline")
    )
    if with_long or before:
        out.append(say("days_long", lim=limit, k=with_long, b=before))
    return out


def statistics(run: dict, setting: dict, confidence: int) -> list[str]:
    stats, conf = run["stats"], f"%{confidence}"
    sources, chosen = stats["sources"], stats["sources"][setting["risk"]]
    level, low, high = average_error(stats, setting["risk"], confidence)
    # an interval without 0 must not end in 0,00
    digits = 2 if level == "right" else decimals([100 * low, 100 * high], 2)
    points = {"m": chosen["diff_mean"], "lo": low, "hi": high}
    points = {key: signed(100 * value, digits) for key, value in points.items()}
    if level == "right":
        out = [say("ci_ok", conf=conf, **points)]
        # another source that is right on average but ranks the patients worse
        worse = [
            (source["auc"], SOURCES[key])
            for key, source in sources.items()
            if chosen["auc"] is not None
            and source["auc"] < chosen["auc"]
            and average_error(stats, key, confidence)[0] == "right"
        ]
        if worse:
            auc, name = min(worse)
            blind = rounded(auc, 3) <= Decimal("0.5")
            key = "ci_other_blind" if blind else "ci_other_weak"
            out.append(say(key, name=name, auc=num(auc, 3)))
    else:
        out = [say("ci_off", dir="fazla" if level == "over" else "az", conf=conf, **points)]
    if stats["mean_show"] is not None and stats["mean_noshow"] is not None:
        came, missed = pct(stats["mean_show"]), pct(stats["mean_noshow"])
        if came == missed:
            out.append(say("dist_same", s=came))
        elif stats["mean_noshow"] > stats["mean_show"]:
            out.append(say("dist_split", n=missed, s=came))
    values, tail = stats["percentiles"], (100 - confidence) / 200
    cut = round(tail * (len(values) - 1))
    return [*out, say("dist_range", conf=conf, lo=pct(values[cut]), hi=pct(values[-1 - cut]))]


# --------------------------------------------------------------------------- day view
def rooms(run: dict, numbers: list[dict], setting: dict, decided: dict) -> list[dict]:
    """End-of-day summary of every room, with the rule and without it."""
    out: list[dict] = [{} for _ in numbers]
    for plan in ("rule", "baseline"):
        waited = [round(sum(room[plan]["waits"]), 1) for room in numbers]
        average = num(run[plan]["wait"], 1)
        for lines, room, total in zip(out, numbers, waited, strict=True):
            key = "rm_top" if total and total == max(waited) else "rm_avg"
            lines[plan] = [say(key, avg=average)] if len(numbers) > 1 else []
            lines[plan] += room_patients(run, room, plan, setting)
            lines[plan] += room_times(room[plan], decided)
    return out


def room_patients(run: dict, room: dict, plan: str, setting: dict) -> list[str]:
    """Patients seen, compared with the other plan, and the extra bookings."""
    base, rule, who = room["baseline"], room["rule"], lower(subject(run, setting))
    if setting["rule"] == "none" and template_kind(run, setting) == "same":
        return [say("rm_seen", n=num(base["seen"]))]
    if rule["seen"] == base["seen"]:
        out = [say("rm_seen_same", who=who, n=num(base["seen"]))]
    else:
        shown, other = (who, rule["seen"]), ("kuralsız", base["seen"])
        if plan == "baseline":
            shown, other = other, shown
        counts = {"n": num(shown[1]), "m": num(other[1])}
        out = [say("rm_seen_diff", who=shown[0], other=other[0], **counts)]
    if plan == "baseline" or setting["rule"] == "none":
        return out
    if rule["extra_booked"]:
        booked = num(rule["extra_booked"])
        return [*out, say("rm_extra", n=booked, parts=outcome(rule, "rm_extra"))]
    if not rule["noslot"]:
        return [*out, say("rm_fits")]
    why = blockers(rule) if setting["zone"] else ""
    return [*out, say("rm_blocked", why=why) if why else say("rm_noone")]


def room_times(day: dict, decided: dict) -> list[str]:
    """Waiting, idle room, closing time, lunch break and emergency case."""
    mean_limit, limit = decided["mean_wait_target_min"], decided["individual_wait_limit_min"]
    waits, out = day["waits"], []
    if any(waits):
        mean = round(sum(waits) / len(waits), 9)
        side = (
            "altında" if mean < mean_limit else "üstünde" if mean > mean_limit else "altında değil"
        )
        digits = decimals([mean], 1)
        while mean != mean_limit and same(mean, mean_limit, digits):
            digits += 1  # does not look like the limit itself
        out.append(say("rm_wait", w=num(mean, digits), lim=mean_limit, where=side))
        over, longest = sum(wait > limit for wait in waits), num(max(waits), 1)
        out.append(say("rm_long_over" if over else "rm_long_ok", m=longest, lim=limit, n=num(over)))
    elif waits:
        out.append(say("rm_no_wait"))
    idle, overtime = day["idle"], day["overtime"]
    out.append(say("rm_idle", i=num(idle, decimals([idle], 0))))
    if overtime:
        late = num(overtime, decimals([overtime], 0))
        out.append(say("rm_ot", t=clock(day["close"]), o=late))
    elif waits:
        out.append(say("rm_ot_none", t=clock(day["close"])))
    if day["lunch"]:
        noon, start, end = day["lunch"]
        if clock(start) == clock(end):
            out.append(say("rm_lunch_none"))
        elif clock(start) != clock(noon):
            out.append(say("rm_lunch_late", l=num(start - noon)))
    if day["emergency"]:
        event = day["emergency"]
        key = "rm_emergency_cut" if event["interruption_count"] else "rm_emergency"
        out.append(say(key, t=clock(event["arrival"]), d=num(event["duration"])))
    return out


# --------------------------------------------------------------------------- statistics tab
def prediction_error(stats: dict) -> dict:
    """Sentences for all days together and for every date with an interval."""
    total, days = stats["overall"], [day for day in stats["days"] if "lo" in day]
    out = []
    if "lo" in total:
        values = {"g": total["days"], "m": signed(total["mean"], 2), "conf": pct(stats["level"], 0)}
        under, over = (sum(d["lo"] > 0 for d in days), sum(d["hi"] < 0 for d in days))
        if not total["lo"] <= 0 <= total["hi"]:
            out.append(say("err_off", dir="az" if total["mean"] > 0 else "fazla", **values))
        else:
            out.append(say("err_ok", **values))
            if under and over:
                out.append(say("err_days_both", u=under, o=over))
    return {"all": out, "days": {day["date"]: [error_of_day(day)] for day in days}}


def error_of_day(day: dict) -> str:
    values = {"d": day_name(day["date"]), "m": signed(day["mean"], 2)}
    if day["lo"] <= 0 <= day["hi"]:
        return say("err_day_ok", **values)
    missed, direction = abs(day["mean"]) / 100 * day["n"], "fazla" if day["mean"] > 0 else "az"
    return say("err_day_off", n=num(day["n"]), k=num(missed), dir=direction, **values)


def control(chart: dict) -> list[str]:
    """Control chart of the daily no-show rate."""
    days, out = chart["days"], []
    above, below = (sum(d["p"] > d["p_ucl"] for d in days), sum(d["p"] < d["p_lcl"] for d in days))
    if above or below:
        out.append(say("cc_classic_out", n=above + below, u=above, d=below))
        if all(d["laney_lcl"] <= d["p"] <= d["laney_ucl"] for d in days):
            out.append(say("cc_laney_in"))
    if rounded(chart["sigma_z"], 2) > 1:
        out.append(say("cc_sigma", z=num(chart["sigma_z"], 2)))
    sides = ((high, list(run)) for high, run in groupby(days, lambda d: d["p"] > chart["p_bar"]))
    runs = [
        (high, period(run[0]["date"], run[-1]["date"])) for high, run in sides if run[0]["run8"]
    ]
    if len(runs) == 2 and runs[0][0] != runs[1][0]:
        (falling, first), (_, second) = runs
        words = ("üstünde", "altında", "düşmüş") if falling else ("altında", "üstünde", "yükselmiş")
        shift = dict(zip(("sa", "sb", "dir"), words, strict=True))
        out += [say("cc_shift", a=first, b=second, **shift), say("cc_followup")]
    return out


def clear(diff: dict) -> bool:
    """True when the interval of a difference leaves out 0."""
    return diff["lo"] > 0 or diff["hi"] < 0


def unchanged(diff: dict) -> bool:
    return diff["mean"] == diff["lo"] == diff["hi"] == 0


def paired_diff(effect: dict, key: str, rule: str) -> dict[str, Decimal]:
    """Difference to no rule; the tiles of this chart round with toFixed."""
    return {name: Decimal(v) for name, v in effect["metrics"][key][rule]["diff"].items()}


def rule_effect(effect: dict, decided: dict) -> list[str]:
    """The selected rule against no rule on the paired room days, then the three rules."""
    out = [say("ef_none")] if effect["selected"] == "none" else selected_rule(effect)
    return [*out, *three_rules(effect, decided), say("ef_source", reps=effect["reps"])]


def selected_rule(effect: dict) -> list[str]:
    rule = effect["selected"]
    name = f"{RULES[rule]} kuralı"
    title = name[0].upper() + name[1:]
    diff = {key: paired_diff(effect, key, rule) for key in METRICS}
    if all(unchanged(d) for d in diff.values()):
        return [say("ef_zero", rule=name)]
    if same(diff["seen"]["mean"], 0) and same(diff["mean_wait"]["mean"], 0):
        return [say("ef_tiny", rule=name, n=signed(diff["seen"]["mean"], 2))]
    digits = {key: decimals(list(d.values()), METRICS[key][1]) for key, d in diff.items()}
    size = {key: num(abs(d["mean"]), digits[key]) for key, d in diff.items()}
    ranges = {key: span(d["lo"], d["hi"], digits[key]) for key, d in diff.items()}
    gain, idle, wait, overtime = (diff[key] for key in METRICS)
    if gain["lo"] > 0 and idle["hi"] < 0 and wait["lo"] > 0 and overtime["hi"] >= 0:
        values = {"n": size["seen"], "nr": ranges["seen"], "i": size["idle"], "ir": ranges["idle"]}
        out = [say("ef_good", rule=title, **values)]
        values = {"w": size["mean_wait"], "wr": ranges["mean_wait"]}
        if overtime["lo"] > 0:
            out.append(say("ef_cost", o=size["overtime"], or_=ranges["overtime"], **values))
        else:
            out.append(say("ef_cost_wait", **values))
    else:
        parts = []
        for key, d in diff.items():
            label, _, unit = METRICS[key]
            mean, low, high = (signed(d[value], digits[key]) for value in ("mean", "lo", "hi"))
            if not unchanged(d):
                parts.append(f"{label} {mean}{unit} ({low} … {high})")
        out = [say("ef_other", rule=title, list="; ".join(parts))]
    return out + significance(diff, pct(effect["level"], 0))


def significance(diff: dict[str, dict], conf: str) -> list[str]:
    zero = [METRICS[key][0] for key, d in diff.items() if unchanged(d)]
    unsure = [METRICS[key][0] for key, d in diff.items() if not unchanged(d) and not clear(d)]
    out = []
    if unsure:
        out.append(say("sig_not", names=listed(unsure)))
    elif len(zero) < len(diff):
        out.append(say("sig_all", conf=conf))
    return [*out, say("sig_same", names=listed(zero))] if zero else out


def three_rules(effect: dict, decided: dict) -> list[str]:
    seen, wait = (
        {rule: paired_diff(effect, key, rule)["mean"] for rule in RULES}
        for key in ("seen", "mean_wait")
    )
    if not any(seen.values()):
        return []
    order = sorted(RULES, key=seen.get, reverse=True)

    def row(values: dict) -> str:
        return "; ".join(f"{RULES[rule]} {signed(values[rule], 1)}" for rule in order)

    out = [say("ef_three", reps=effect["reps"], seen=row(seen), wait=row(wait))]
    # compare only what the rounded numbers show
    gains, waits = ([rounded(values[rule], 1) for rule in order] for values in (seen, wait))
    if len(set(gains)) == len(set(waits)) == len(order):
        slowest = order[waits.index(max(waits))]
        if waits == sorted(waits, reverse=True):
            out.append(say("ef_tradeoff"))
        elif slowest != order[0]:
            out.append(say("ef_best", a=f"{RULES[order[0]]} kuralı", b=f"{RULES[slowest]} kuralı"))
    limit = decided["mean_wait_target_min"]
    over = [RULES[r] for r in order if effect["metrics"]["mean_wait"][r]["mean"] >= limit]
    if over:
        return [*out, say("ef_limit_over", lim=limit, names=listed(over))]
    return [*out, say("ef_limit_ok", lim=limit)]


# --------------------------------------------------------------------------- calibration tab
def calibration(check: dict, errors: dict[str, float], decided: dict) -> list[str]:
    """Calibration check of one model; `errors` holds the calibration error of both models."""
    groups, threshold = check["groups"], decided["threshold"]
    inside = sum(group["lo"] <= group["predicted"] <= group["hi"] for group in groups)
    key = "cal_some" if inside else "cal_no_group"
    out = [say(key, g=len(groups), n=inside, conf=pct(check["level"], 0))]

    def rates(group: dict) -> dict:
        return {"i": group["group"], "p": pct(group["predicted"]), "o": pct(group["observed"])}

    worst = max(groups, key=lambda group: abs(group["observed"] - group["predicted"]))
    out.append(say("cal_worst", **rates(worst)))
    at = next((group for group in groups if threshold <= group["p_max"]), None)
    if at:
        out.append(say("cal_threshold", thr=pct(threshold, 0), **rates(at)))
    if check["slope_ok"]:
        low, high = (num(limit, 2) for limit in check["limits"]["slope"])
        out.append(say("cal_slope_in", s=num(check["slope"], 2), lo=low, hi=high))
    rate = sum(group["n"] * group["observed"] for group in groups) / check["n"]
    constant = rate * (1 - rate)  # Brier score of the same risk for everybody
    if rounded(check["brier"], 4) < rounded(constant, 4):
        values = {"b": num(check["brier"], 4), "rate": pct(rate), "ref": num(constant, 4)}
        out.append(say("cal_brier", **values))
    if not same(errors["rf"], errors["lr"], 2):
        best = "rastgele orman" if errors["rf"] < errors["lr"] else "lojistik regresyon"
        values = {source: num(errors[source], 2) for source in ("rf", "lr")}
        out.append(say("cal_compare", best=best, **values))
    return out


# --------------------------------------------------------------------------- replication test
def replication(test: dict, decided: dict) -> list[str]:
    """Pass count, criterion and differences of a finished replication test."""
    rule = test["cfg"].get("rule", {}).get("type", "none")
    diff = {m["key"]: {"mean": m["diff"], "lo": m["lo"], "hi": m["hi"]} for m in test["metrics"]}
    if all(unchanged(d) for d in diff.values()):
        return [say("rep_zero") if rule == "none" else say("ef_zero", rule=f"{RULES[rule]} kuralı")]
    main = {m["key"]: m for m in test["metrics"] if m["primary"]}
    diff = {key: diff[key] for key in main}
    out = [*pass_lines(test), *difference_lines(diff, main["mean_wait"]["rule_mean"], decided)]
    out += significance(diff, pct(1 - test["alpha_used"]))
    return out + limit_lines(test, decided)


def pass_lines(test: dict) -> list[str]:
    plan = test["plan"]
    main = {m["key"]: m for m in plan["metrics"] if m["primary"]}
    pilot = main["seen"]["pilot"]
    low, high = signed(min(pilot), 2), signed(max(pilot), 2)
    if low == high:
        out = [say("rep_pilot_same", k=plan["k0"], d=low)]
    else:
        out = [say("rep_pilot", k=plan["k0"], lo=low, hi=high)]
    if plan["R"] == plan["k0"]:
        out.append(say("rep_enough"))
    else:
        most = max(main, key=lambda key: main[key]["need_R"] or 0)
        values = {"g": pct(plan["gamma"], 0), "n": num(plan["need_R"]), "m": METRICS[most][0]}
        out.append(say("rep_need", **values))
    if plan["capped"]:
        out.append(say("rep_capped", n=num(plan["need_R"]), max=num(plan["R"])))
    if test["R"] != plan["R"]:
        out.append(say("rep_more", a=num(plan["R"]), b=num(test["R"])))
    if test["criterion_met"]:
        return [*out, say("rep_met", n=num(test["R"]), g=test["G"])]
    return [*out, say("rep_not_met", n=num(test["R"]))]


def limit_lines(test: dict, decided: dict) -> list[str]:
    """Waits above the individual limit, as an average over the passes, and their two causes."""
    limit = decided["individual_wait_limit_min"]
    rows = {m["key"]: m for m in test["metrics"]}
    count, noon = (rows[key]["rule_mean"] for key in ("long_waits", "long_waits_noon"))
    if not count:
        return [say("rep_long_none", lim=limit)]
    digits = decimals([count, noon], 1)
    queue = rounded(count, digits) - rounded(noon, digits)  # the parts add up to the count
    base = rows["long_waits"]["base_mean"]
    share = "%" + num(rows["long_share"]["rule_mean"], 3)
    values = {"n": num(count, digits), "p": share}
    values["b"] = num(base, decimals([base], 1) if base else 0)
    causes = {"rep_long_queue": queue, "rep_long_noon": rounded(noon, digits)}
    parts = [say(key, x=num(x, digits)) for key, x in causes.items() if x]
    why = say("rep_long_why", parts=", ".join(parts))
    return [say("rep_long", lim=limit, g=test["G"], **values), why]


def difference_lines(diff: dict[str, dict], wait: float, decided: dict) -> list[str]:
    """The differences whose interval leaves out 0; `wait` is the mean wait with the rule."""
    out = []
    for key in ("seen", "idle", "mean_wait"):
        d, more = diff[key], diff[key]["mean"] > 0
        if not clear(d):
            continue
        digits = decimals(list(d.values()), 2)
        values = {"d": num(abs(d["mean"]), digits), "r": span(d["lo"], d["hi"], digits)}
        if key != "mean_wait":
            out.append(say(f"rep_{key}", dir="çok" if more else "az", **values))
        elif more:
            limit = decided["mean_wait_target_min"]
            where = "altında" if wait < limit else "üstünde"
            out.append(say("rep_wait_up", w=num(wait, 2), lim=limit, where=where, **values))
        else:
            out.append(say("rep_wait_down", **values))
    return out
