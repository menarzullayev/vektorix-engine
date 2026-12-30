# F7 (juftlik savdosi), 1-bosqich: qoida, farqlar va signal soni

- **Sana:** 2026-12-30. **Holat:** YOPILDI, 0 sinov, N = 141 o'zgarmaydi (egasi qarori, 2026-12-30, koordinator orqali). Foyda, yo'nalish natijasi yoki PF **hisoblanmagan**.
- **Xulosa:** asl manba qoidasi 10 yilda bitta juftlikda **9–20 ta** signal beradi, kerak bo'lgani 100. Sinovlar soni: **0**.
- **Kod:** `vektorix/backtest/f7_signals.py`, `scripts/f7_signal_counts.py`, testlar `tests/unit/test_f7_signals.py` (7 ta). To'liq sanoq: `docs/research/f7/F7_SIGNAL_COUNTS.json`.

## 1. Asl manba qoidasi

Manba: Gatev, Goetzmann, Rouwenhorst, "Pairs Trading: Performance of a Relative Value Arbitrage Rule", *Review of Financial Studies* 19(3), 2006. O'qilgani: Yale ICF Working Paper 08-03 (2006-yil fevral), 2.1, 2.2, 3.2 va 3.3-bo'limlar. NBER nusxasi 403 qaytardi, shuning uchun matn uchinchi tomon joylagan nusxadan (`c.mql5.com`) olindi; jurnaldagi yakuniy matn ochilmadi.

| Band | Qoida |
|---|---|
| Tanlash davri | 12 oy, kunlik narx. Har narx 1 ga keltiriladi, kvadrat farqlar yig'indisi eng kichik juftlik tanlanadi |
| Savdo davri | keyingi 6 oy |
| Kirish | keltirilgan narxlar farqi tanlash davridagi 2 standart og'ishdan oshsa: qimmati sotiladi, arzoni olinadi, har oyoqda teng dollar |
| Chiqish | narxlar keyingi marta kesishganda yoki savdo davrining oxirgi kunida; keyin qayta ochilishi mumkin |
| Stop-Loss | **yo'q** |
| Bozor | AQSh aksiyalari, minglab nomzoddan tanlangan juftliklar |

Maqolaning o'zida eng yaqin 5 juftlik 6 oyda o'rtacha 2.02 marta ochilgan va pozitsiya o'rtacha 3.75 oy ushlangan. Bizda 18 ta to'liq savdo davri bor: 18 × 2.02 ≈ 36 bitim. Ya'ni bitta juftlikda 100 bitim bu qoidada maqolaning o'z chastotasida ham chiqmaydi.

## 2. Reyestrdagi ta'rif bilan farq

`ROADMAP_TASK_REGISTER.md` F7 uchun qoida bermaydi, faqat β qoidasi va ikki oyoqli xarajatni talab qiladi. Qoida `HYPOTHESIS_CARDS_V4.md` va `F7_design.md` da.

| Band | Asl manba | Reyestr / dizayn |
|---|---|---|
| Shamcha | kunlik | H1 |
| Farq | keltirilgan narxlar ayirmasi, nisbat 1:1 | log(EURUSD) − β·log(GBPUSD), β har soatda qayta baholanadi |
| Oyna | 12 oy, 6 oyga qotirilgan | 120 yoki 480 soat, siljuvchi |
| Juftlik tanlash | eng kichik masofa | oldindan berilgan bitta juftlik |
| Stop | yo'q | \|z\| ≥ 3.5 |
| Ruxsat shartlari | yo'q | kointegratsiya (B1), β chegarasi (B2a), β aniqligi (B2b), qaytish tezligi (B3) |

Reyestrdagi F7 shu manbaning sinovi emas, bizning boshqa qoidamiz.

**"Bitta instrument" talabi F7 ga to'g'ri kelmaydi:** har bitim ikki oyoqdan iborat. Bitta instrumentdagi muqobili EURGBP, u bizning ma'lumotda yo'q. Shu sababli sanoq juftlik bo'yicha berildi.

## 3. Signal soni, 2016-10…2026-10

Shamlar F6 yuklagichidan (`clean_ticks`, commit `96136bc`), bid narx. Bir vaqtda bitta pozitsiya. Birinchi 12 oy tanlash davri, savdo 2017-10 dan.

### Asl manba qoidasi

Maqolaning o'qilgan bo'limlari savdo davri boshida narxlar qayta 1 ga keltirilishini aytmaydi, shuning uchun ikkala o'qish ham sanaldi.

| Juftlik | Davom etgan narx | Qayta keltirilgan | Boshlanish oyi 0–5 oyga surilganda |
|---|---|---|---|
| EURUSD/GBPUSD | **20** | **15** | 11–23 |
| EURUSD/XAUUSD | 19 | 9 | 7–19 |
| GBPUSD/XAUUSD | 18 | 11 | 7–18 |
| Uchalasi birga | 57 | 35 | |

Uchala juftlik qo'shilganda ham 100 ga yetmaydi. Asosiy sanoq (yuqoridagi 6 son) alohida yozilgan kod bilan qayta sanaldi, farq yo'q.

### Reyestr qoidasi, EURUSD/GBPUSD

"3% ga sig'adi": lotlar nisbati β ga ±0.05 mos keladigan eng kichik lot juftligida stop zarari $1.5 ($50) yoki $3 ($100) dan oshmaydi; equity boshlang'ich qiymatda deb olingan, shuning uchun bu taxmin. "Xarajat ≤ 15%": S1 dagi median spread bo'yicha (EURUSD 7, GBPUSD 9 punkt), F6 dagi bayroq chegarasi.

| Oyna, z | Shartlarsiz (a) | Shartlarsiz (b) $50 / $100 | (b) va xarajat ≤ 15%, $50 / $100 | Barcha shartlar bilan (a) | Barcha shartlar bilan (b) $50 / $100 |
|---|---|---|---|---|---|
| 120 soat, 2.0 | 1029 | 45 / 159 | 0 / 7 | **42** | 5 / 21 |
| 120 soat, 2.5 | 806 | 103 / 253 | 0 / 1 | **22** | 7 / 15 |
| 480 soat, 2.0 | 320 | 0 / 5 | 0 / 1 | **8** | 0 / 0 |
| 480 soat, 2.5 | 262 | 3 / 9 | 0 / 0 | **1** | 0 / 0 |

- β sharti S2 uchun majburiy qilingan (D-131). U bilan eng ko'pi 42 bitim. Sonni asosan B1 kesadi (1029 dan 72).
- Shartlarsiz 120 soat, z ≥ 2.5 varianti (b) da ham 100 dan oshadi (103 / 253). Lekin 3% ga sig'adigan bitimlar kirishdan stopgacha masofasi juda kichik bo'lganlari: $50 da **hech birida**, $100 da **bittasida** spread riskning 15% idan kam. Bu variant asl manba qoidasi ham emas.
- XAUUSD li juftliklarda barcha shartlar bilan eng ko'pi 13 bitim. B2a (\|β − 1\| ≤ 0.5) EUR/GBP uchun yozilgan, oltinga ma'nosi yo'q.

## 4. Eski S1 sanog'ida xato

`research/tools/f6_f7_s1_counts.py` dagi 229 ta kirish noto'g'ri formuladan chiqqan: o'tgan har bir shamga o'zining β qiymati qo'llanib, keyin o'rtacha olingan. β siljiganda "spred" narx o'zgarmasa ham siljiydi. O'sha formula va davr bilan bizda 232 chiqdi (farq mid o'rniga bid va hafta oxiri tozalashidan bo'lishi mumkin, tekshirilmagan). To'g'ri formulada son ancha katta (yuqoridagi jadval). D-131 dagi "≥ 200 faqat bitta variantda" degan xulosa shu xatoga tayangan.

`F7_WITHDRAWAL.md` da shartlardan keyingi son "UNKNOWN" edi. Endi ma'lum: 42, 22, 8, 1.

## 5. Oldingi qaror bilan ziddiyat

- **2026-11-21 (D-133, OD-4), egasi:** F7 qaytarib olingan. Sabablar: tuzilishi ikki oyoqli EURGBP, β beqaror, xarajat ~3.2 pip, FX bo'yicha dalil yo'q. Qayta ko'rish sharti: tekshirilgan EURGBP tick ma'lumoti. U `data` da yo'q, shart bajarilmagan.
- **2026-12-30, F6 spetsifikatsiyasi §2:** egasining 36 sinovlik byudjetida F7 yana sanab o'tilgan. `decisions.md` da F7 ni qaytarish haqida yozuv topilmadi.
- `ROADMAP_TASK_REGISTER.md` da F7 hali "S2 kutmoqda" deb turibdi, D-133 aks etmagan.

## 6. Taklif (qabul qilindi)

1. F7 yopilsin: "asl qoidada namuna yetarli emas". Sinov yugurtirilmaydi, spetsifikatsiya yozilmaydi.
2. DSR uchun N = 141 o'zgartirilmasin; kamaytirish natijalarni yengillashtiradi.
3. Reyestrdagi F7 qatori D-133 va shu hujjatga moslansin (bu PR reyestrga tegmaydi).

## 7. Cheklovlar va tekshirilmagan joylar

- Jurnaldagi yakuniy matn (yuqorida).
- B2b dagi Newey–West kechikishi dizaynda berilmagan; `4·(n/100)^(2/9)` ishlatildi. Boshqa qiymat 42 ni biroz o'zgartirishi mumkin, lekin B1 yolg'iz o'zi 72 qoldiradi, ya'ni 100 ga yetmaydi.
- B1 kritik qiymati MacKinnon (2010), 2-jadval bilan solishtirildi (N = 2, konstanta, 5%), mos. Uchinchi had (1/n³) qo'shilmagan, 120 soatda ta'siri 0.0002 dan kichik.
- Reyestrdagi vaqt bo'yicha chiqish uzunligi berilmagan, shuning uchun qo'llanmadi. U qo'shilsa shartlarsiz son oshishi mumkin.

## 8. Qayta yurgizish

```
python scripts/f7_signal_counts.py --data <PROJECT_ROOT>\data\curated\exness --cache <papka> --out <hisobot.json>
```
