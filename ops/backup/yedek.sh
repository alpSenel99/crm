#!/bin/sh
# Teşkilat CRM yedekleme aracı.
#
#   yedek dongu                      → her BACKUP_INTERVAL_HOURS saatte bir yedek al (servisin varsayılanı)
#   yedek simdi                      → hemen bir yedek al
#   yedek liste                      → mevcut yedekleri göster
#   yedek geri-yukle DOSYA [VERITABANI]
#        → yedeği geri yükler. VERITABANI verilmezse canlı veritabanının ÜZERİNE yazar (önce uygulamayı
#          durdurun). Başka bir ad verilirse o veritabanı yeni oluşturulur: geri yükleme denemesi için.
#
# Yedek = tek dosya: crm-YYYYMMDD-HHMMSS.tar (db.dump + media.tar.gz). BACKUP_PASSPHRASE doluysa .tar.gpg
# olarak AES-256 ile şifrelenir; parola kaybolursa yedek açılamaz.
set -eu

BACKUP_DIR="${BACKUP_DIR:-/backups}"
MEDIA_DIR="${MEDIA_DIR:-/media}"
KEEP_DAYS="${BACKUP_KEEP_DAYS:-14}"
INTERVAL_HOURS="${BACKUP_INTERVAL_HOURS:-24}"
PGHOST="${PGHOST:-postgres}"
export PGHOST PGUSER="$POSTGRES_USER" PGPASSWORD="$POSTGRES_PASSWORD"

log() { echo "[yedek $(date -u +%Y-%m-%dT%H:%M:%SZ)] $*"; }

yedek_al() {
	umask 077
	mkdir -p "$BACKUP_DIR"
	ts=$(date -u +%Y%m%d-%H%M%S)
	work=$(mktemp -d)
	trap 'rm -rf "$work"' EXIT
	pg_dump -d "$POSTGRES_DB" --format=custom --file="$work/db.dump"
	if [ -d "$MEDIA_DIR" ]; then tar -C "$MEDIA_DIR" -czf "$work/media.tar.gz" .; else tar -czf "$work/media.tar.gz" -T /dev/null; fi
	out="$BACKUP_DIR/crm-$ts.tar"
	tar -C "$work" -cf "$out.part" db.dump media.tar.gz
	if [ -n "${BACKUP_PASSPHRASE:-}" ]; then
		printf %s "$BACKUP_PASSPHRASE" | gpg --batch --yes --quiet --pinentry-mode loopback --passphrase-fd 0 \
			--symmetric --cipher-algo AES256 --output "$out.gpg.part" "$out.part"
		rm -f "$out.part"
		mv "$out.gpg.part" "$out.gpg"
		out="$out.gpg"
	else
		mv "$out.part" "$out"
	fi
	rm -rf "$work"
	trap - EXIT
	# Saklama süresi: KVKK gereği kişisel veri içeren yedekler gereğinden uzun tutulmaz
	find "$BACKUP_DIR" -maxdepth 1 -name 'crm-*.tar*' -type f -mtime +"$KEEP_DAYS" -print -delete | sed 's/^/silindi: /'
	# Panel (root olmayan kullanıcı) son yedek zamanını okuyabilsin; yedeklerin kendisi yalnızca root'a açık
	date -u +%Y-%m-%dT%H:%M:%SZ > "$BACKUP_DIR/son-basarili-yedek"
	chmod 644 "$BACKUP_DIR/son-basarili-yedek"
	log "tamam: $(basename "$out") ($(du -h "$out" | cut -f1))"
}

geri_yukle() {
	file="${1:?Kullanım: yedek geri-yukle DOSYA [VERITABANI]}"
	target="${2:-$POSTGRES_DB}"
	[ -f "$file" ] || file="$BACKUP_DIR/$file"
	[ -f "$file" ] || { log "dosya bulunamadı: $1"; exit 1; }
	work=$(mktemp -d)
	trap 'rm -rf "$work"' EXIT
	case "$file" in
	*.gpg)
		[ -n "${BACKUP_PASSPHRASE:-}" ] || { log "şifreli yedek için BACKUP_PASSPHRASE gerekli"; exit 1; }
		printf %s "$BACKUP_PASSPHRASE" | gpg --batch --quiet --pinentry-mode loopback --passphrase-fd 0 \
			--decrypt --output "$work/yedek.tar" "$file"
		;;
	*) cp "$file" "$work/yedek.tar" ;;
	esac
	tar -C "$work" -xf "$work/yedek.tar"
	if [ "$target" = "$POSTGRES_DB" ]; then
		log "canlı veritabanının ($target) üzerine yazılıyor"
		pg_restore -d "$target" --clean --if-exists --no-owner --exit-on-error "$work/db.dump"
		if [ -d "$MEDIA_DIR" ] && [ -w "$MEDIA_DIR" ]; then
			tar -C "$MEDIA_DIR" -xzf "$work/media.tar.gz"
			log "medya dosyaları geri yüklendi"
		fi
	else
		log "deneme veritabanı oluşturuluyor: $target"
		createdb "$target"
		pg_restore -d "$target" --no-owner --exit-on-error "$work/db.dump"
	fi
	members=$(psql -d "$target" -tAc "select count(*) from members" 2>/dev/null || echo "?")
	log "geri yükleme tamam: $target (üye sayısı: $members)"
}

case "${1:-dongu}" in
dongu)
	log "her $INTERVAL_HOURS saatte bir yedek alınacak, $KEEP_DAYS günden eskiler silinecek"
	while true; do
		yedek_al || log "HATA: yedek alınamadı"
		sleep $((INTERVAL_HOURS * 3600))
	done
	;;
simdi) yedek_al ;;
liste) ls -lh "$BACKUP_DIR" | grep -E 'crm-|son-basarili' || log "henüz yedek yok" ;;
geri-yukle) shift; geri_yukle "$@" ;;
*) echo "Komutlar: dongu | simdi | liste | geri-yukle DOSYA [VERITABANI]"; exit 2 ;;
esac
