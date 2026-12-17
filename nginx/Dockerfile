FROM nginx:1.29-alpine

# Config disalin ke image, bukan di-bind mount. Di Windows, file sharing Docker Desktop kadang macet,
# sehingga container yang membaca file lewat mount gagal start. Setelah mengubah nginx.conf:
#   docker compose up -d --build nginx
COPY nginx.conf /etc/nginx/nginx.conf
# Config yang salah menggagalkan build, jadi container nginx lama tetap berjalan.
RUN nginx -t
