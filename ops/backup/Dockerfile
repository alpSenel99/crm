# Yedekleme servisi: pg_dump/pg_restore (veritabanıyla aynı ana sürüm) + şifreleme için gnupg
FROM postgres:17-alpine
RUN apk add --no-cache gnupg tzdata
COPY yedek.sh /usr/local/bin/yedek
RUN chmod +x /usr/local/bin/yedek
ENTRYPOINT ["yedek"]
CMD ["dongu"]
