# Өгөгдлийн хандалт тохируулах (GEE, FIRMS)

1-р үе шатны Sentinel-2, DEM, ERA5-Land (Google Earth Engine) болон идэвхтэй галын цэг (NASA FIRMS)
өгөгдөлд хандахад хэрэгтэй. Нууц утга **зөвхөн** `.env` болон `.secrets/` хавтаст хадгалагдана; хоёулаа
git-ээс хасагдсан.

## 1. Google Earth Engine (≈10 минут)

### 1.1 Cloud project бүртгэх (browser дээр, өөрөө)

1. https://code.earthengine.google.com/register руу Google бүртгэлээрээ нэвтэрнэ.
2. **Use with a noncommercial or research project** → **Unpaid usage** → төрөл:
   **Academia & Research** сонгоно.
3. **Create a new Google Cloud Project** → ID жишээ нь `mfis-forest200-<таны нэр>` (жижиг үсэг,
   зураас). Энэ ID-г тэмдэглэж авна.
4. Нөхцөлийг уншаад баталгаажуулна. Earth Engine API тухайн project-д автоматаар идэвхжинэ;
   идэвхгүй бол https://console.cloud.google.com/apis/library/earthengine.googleapis.com дээр **Enable**.

> Квот (CLAUDE.md §11): үнэгүй **Community** түвшин сард 150 EECU-цаг. **Contributor** (1,000) нь
> billing account холбохыг шаарддаг (төлбөр авахгүй). Эхлээд Community хангалттай — pipeline бүх
> үр дүнг COG болгон кэшлэж, дахин тооцохгүй.

### 1.2 Project ID-г `.env`-д бичих

Репогийн үндсэн хавтсын `.env` файлыг (аль хэдийн үүссэн) нээгээд:

```dotenv
GEE_PROJECT=mfis-forest200-xxxx
```

### 1.3 Нэвтрэх (нэг удаа)

```powershell
docker compose run --rm pipelines earthengine authenticate --auth_mode=notebook
```

1. Терминал дээр холбоос гарна — browser-т нээнэ.
2. Google бүртгэлээрээ нэвтэрч, 1.1-д үүсгэсэн project-оо сонгоод зөвшөөрнө.
3. Гарч ирсэн **authorization code**-ийг хуулж терминалд буулгаад Enter.
4. Token `.secrets/earthengine/credentials`-д хадгалагдана (git-д орохгүй).

**Token хүчингүй болох.** 2026-11-26-нд авсан token 2026-12-03-нд «invalid_grant: Token has been expired or revoked» алдаа өгсөн
(ойролцоогоор 7 хоног). Тэр үед scheduler-ийн FWI шинэчлэл болон GEE шаардлагатай pipeline зогсоно (`data/live/status.json`-ийн `fwi.error`).
Дээрх командыг дахин ажиллуулж шинэчилнэ. Удаан хугацаанд хүнгүй ажиллуулах бол доорх service account-ыг ашиглана.

## 2. NASA FIRMS MAP_KEY (≈2 минут)

1. https://firms.modaps.eosdis.nasa.gov/api/map_key/ → и-мэйл хаягаа оруулж **Get MAP_KEY**.
2. И-мэйлээр ирсэн 32 тэмдэгтийн түлхүүрийг `.env`-д:

```dotenv
FIRMS_MAP_KEY=xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

Хязгаар: 10 минутад 5,000 гүйлгээ; pipeline өдөрт 1–2 удаа татна.

## 3. Шалгах

```powershell
docker compose run --rm pipelines python -m pipelines.common.check_access
```

Хүлээгдэх үр дүн:

```text
[OK  ] Google Earth Engine: project=mfis-forest200-xxxx; Sentinel-2 sample=3 images; DEM bands=['DEM', ...]
[OK  ] NASA FIRMS: MAP_KEY valid; transactions 0/5000 per 10 min
```

Түлхүүр, token-ийг хэзээ ч чатад, issue-д, commit-д бичихгүй. Багийн гишүүн бүр өөрийн
`.env`, `.secrets/`-ийг тус тусдаа үүсгэнэ.

## Нэмэлт: service account (сервер дээр)

Хүнгүй ажиллах сервер/CI-д: Cloud Console → IAM → Service Accounts → түлхүүр (JSON) үүсгэж
`.secrets/earthengine/sa.json` болгон хадгалаад `.env`-д:

```dotenv
GEE_SERVICE_ACCOUNT=mfis-pipeline@<project>.iam.gserviceaccount.com
GEE_SERVICE_ACCOUNT_KEY_FILE=/root/.config/earthengine/sa.json
```

Service account-д тухайн project дээр IAM-аар **Earth Engine Resource Viewer** (`roles/earthengine.viewer`,
бичих шаардлагатай бол `roles/earthengine.writer`) болон **Service Usage Consumer**
(`roles/serviceusage.serviceUsageConsumer`) эрх олгоно.

> Бүртгэлийн хуудасны товчны нэрс Google-ийн шинэчлэлээр бага зэрэг өөрчлөгдсөн байж болно;
> гол нь: noncommercial бүртгэл + Earth Engine API идэвхтэй Cloud project.
