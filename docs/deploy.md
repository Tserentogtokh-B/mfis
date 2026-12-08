# Үнэгүй сервер дээр байршуулах (deploy) ба шинэчлэх (redeploy)

MFIS нь 9 үйлчилгээтэй (PostGIS, Django, Celery, TiTiler, Martin, Next.js…), ~7 GB өгөгдөлтэй. Render,
Railway, Vercel-ийн үнэгүй багц (512 MB RAM, байнгын диск байхгүй) хүрэлцэхгүй. Хүрэлцэх цорын ганц
үнэгүй сонголт нь **Oracle Cloud Always Free** (Ampere ARM VM: 4 CPU, 24 GB RAM, 200 GB диск).

## 1. Нэг удаа: сервер бэлтгэх (~30 мин)

1. **Данс:** <https://www.oracle.com/cloud/free/> дээр бүртгүүлнэ. Карт зөвхөн баталгаажуулалтад, «Always Free» нөөц төлбөргүй.
2. **VM үүсгэх:** Compute → Instances → Create.
   - Image: **Ubuntu 24.04**.
   - Shape: **VM.Standard.A1.Flex**, 4 OCPU, 24 GB.
   - Boot volume: 100 GB.
   - Нийтийн IP авна; өөрийн SSH public key-г оруулна.
3. **Порт нээх:** VCN → Security List → Ingress rules: TCP **80** ба **443** (0.0.0.0/0). Сервер дээр:

   ```bash
   sudo iptables -I INPUT 6 -p tcp --dport 80 -j ACCEPT && sudo iptables -I INPUT 6 -p tcp --dport 443 -j ACCEPT && sudo netfilter-persistent save
   ```

4. **Docker суулгах:**

   ```bash
   curl -fsSL https://get.docker.com | sudo sh && sudo usermod -aG docker $USER && newgrp docker
   ```

5. **Кодоо татах.** Репо private тул deploy key ашиглана:
   - Сервер дээр `ssh-keygen -t ed25519`, `~/.ssh/id_ed25519.pub`-ийг GitHub → repo → Settings → Deploy keys-д (read-only) нэмнэ.
   - Дараа нь:

   ```bash
   git clone git@github.com:<таны-нэр>/<repo>.git ~/project2 && cd ~/project2
   ```

6. **Домэйн:** үнэгүй хувилбар нь IP-д суурилсан `sslip.io` нэр. Жишээ нь IP 141.1.2.3 бол `141-1-2-3.sslip.io`. Caddy HTTPS гэрчилгээг автоматаар авна.
7. **`.env` үүсгэх:** `cp .env.example .env`, дараа нь дор хаяж эдгээрийг бөглөнө:

   ```bash
   MFIS_DOMAIN=141-1-2-3.sslip.io
   DJANGO_SECRET_KEY=<урт санамсаргүй мөр: openssl rand -hex 32>
   POSTGRES_PASSWORD=<хүчтэй нууц үг>
   FIRMS_MAP_KEY=<таны FIRMS түлхүүр>
   ```

   `.env`-ийг git-д хэзээ ч оруулахгүй (§11).

   GEE түлхүүр серверт заавал хэрэггүй: түүнгүйгээр FIRMS дохио ажиллаж, өдрийн FWI нь хамгийн сүүлд хуулсан огноогоороо харагдана. FWI-г сервер дээр өөрөө шинэчлүүлэх бол `GEE_PROJECT`-ийг оруулж, scheduler-т Earth Engine-ийн **service account** түлхүүр (`GEE_SERVICE_ACCOUNT`, `GEE_SERVICE_ACCOUNT_KEY_FILE`) өгнө. Хувийн OAuth токен (`earthengine authenticate`) ойролцоогоор 7 хоногийн дараа хүчингүй болдог тул серверт тохиромжгүй. Scheduler шинэ FWI бичсэний дараа worker таван минут тутам `load_layers --weather-only`-оор шинэ огноог нийтэлнэ. [Earth Engine хандалт тохируулах](setup_access.md)
8. **Өгөгдөл хуулах.** Өөрийн компьютер дээр Git Bash-аар, `gee_cache` гэх мэт pipeline кэшийг хасна:

   ```bash
   scripts/sync_data.sh ubuntu@141.1.2.3
   ```

9. **Асаах.** Сервер дээр:

   ```bash
   cd ~/project2 && scripts/deploy.sh
   ```

   Эхний build 10–20 минут үргэлжилнэ. Дараа нь `https://141-1-2-3.sslip.io/mn` нээгдэнэ.

## 2. Шинэчлэх (redeploy)

**Код өөрчилсний дараа:** өөрийн компьютерээс `git push`, дараа нь сервер дээр:

```bash
cd ~/project2 && scripts/deploy.sh
```

Скрипт `git pull` хийж, өөрчлөгдсөн image-ийг дахин build хийн, үйлчилгээг шинэчилнэ. Мөн давхарга, загвар, лавлах түүврийг ачаална. Migration backend асахад автоматаар хийгдэнэ.

**Өгөгдөл (COG, лавлах түүвэр) өөрчилсний дараа:** өөрийн компьютер дээр

```bash
scripts/sync_data.sh ubuntu@141.1.2.3
```

дараа нь сервер дээр `scripts/deploy.sh`.

## 3. Хэрэгтэй тушаалууд (сервер дээр)

```bash
alias dc='docker compose -f docker-compose.yml -f docker-compose.prod.yml'
dc ps                       # үйлчилгээний төлөв
dc logs -f backend          # лог (frontend, caddy, scheduler…)
dc restart frontend         # нэг үйлчилгээг дахин асаах
dc exec backend python manage.py load_fires   # түймрийн хүснэгтийг дахин ачаалах
```

## 4. Анхаарах

- **ARM сервер:** бүх image ARM64 дээр build/pull хийгдэх ёстой. Ямар нэг image татагдахгүй бол (`no matching manifest`) тухайн image-ийн arm64 tag-ийг шалгана; хамгийн магадлалтай нь `postgis/postgis`. Үгүй бол `docker-compose.prod.yml`-д `platform`-ыг тохируулна.
- **Нөөц:** өгөгдлийн сан `pgdata` volume-д. Үе үе нөөцлөнө:

  ```bash
  dc exec postgis pg_dump -U mfis mfis > backup.sql
  ```

- **Тэмдэглэх хуудас** (`/mn/reference`) нэвтрэлтгүй. Олон нийтэд нээхээс өмнө хаана, эсвэл зөвхөн багийнхандаа холбоос өгнө.
- Oracle идэвхгүй (CPU < 20%) «Always Free» VM-ийг 7 хоногийн дараа зогсоож болзошгүй. Ачаалал бага бол Oracle-ийн мэдэгдлийг шалгана.

## 5. Одоогийн сервер (2026-12-01): Azure for Students

- **Хаяг:** `https://<IP-зураастай>.sslip.io/mn` (жинхэнэ хаяг: git-д ороогүй `docs/deploy.local.md`).
  - VM `<vm-нэр>`, resource group `<resource-group>`.
  - Standard_B2s_v2 (2 vCPU, 8 GB + 4 GB swap), southeastasia.
- **SSH:** энэ компьютерийн `~/.ssh/id_ed25519`-аар `ssh <user>@<server-ip>`.
- **Код:** GitHub-аас биш, серверийн `~/mfis.git` repo-оос татна. Энэ компьютерт `azure` нэртэй remote нэмэгдсэн.
- **Шинэчлэх (redeploy):** өөрийн компьютерээс Git Bash-аар:

  ```bash
  git push origin main && git push azure main
  ssh <user>@<server-ip> 'cd ~/project2 && bash scripts/deploy.sh'
  ```

- **Өгөгдөл шинэчлэх:** өөрийн компьютерээс:

  ```bash
  scripts/sync_data.sh <user>@<server-ip> ~/project2
  ```

  `sync_data.sh` нь WorldCover, Hansen, ERA5 зэрэг pipeline-ийн түүхий файлыг ч хуулна (~7 GB). Зөвхөн вэбд хэрэгтэйг (~2.8 GB) хуулахыг хүсвэл тэдгээрийг `--exclude`-д нэмнэ.
- **Кредит хэмнэх:** ашиглахгүй үедээ Portal → `<vm-нэр>` → **Stop**. Дахин асаахад IP өөрчлөгдөж болно.
  - Тэгвэл `.env`-ийн `MFIS_DOMAIN`, `CORS_ALLOWED_ORIGINS`-ийг шинэ IP-ээр засаад `scripts/deploy.sh` ажиллуулна. Frontend дахин build хийгдэнэ.
