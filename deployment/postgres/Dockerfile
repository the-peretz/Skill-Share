FROM postgres:16
# Peer authentication resolves the client's numeric UID in this container.
RUN useradd --no-create-home --uid 10001 --shell /usr/sbin/nologin skillshare
COPY pg_hba.conf pg_ident.conf /etc/
COPY bootstrap.sql /docker-entrypoint-initdb.d/
COPY --chmod=755 init.sh /usr/local/bin/skillshare-init
ENTRYPOINT ["skillshare-init"]
CMD ["postgres", "-c", "listen_addresses=", "-c", "hba_file=/etc/pg_hba.conf", "-c", "ident_file=/etc/pg_ident.conf"]
