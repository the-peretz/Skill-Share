root /usr/share/nginx/html;
resolver 127.0.0.11 valid=3s ipv6=off;
client_max_body_size 8m;
add_header X-Content-Type-Options nosniff always;
add_header Referrer-Policy no-referrer always;
add_header Permissions-Policy "camera=(), microphone=(), geolocation=()" always;
add_header Content-Security-Policy "default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'" always;

# Model drafting and review can take up to four minutes.
location ~ ^/(api/assist|api/authoring|mcp)$ {
    set $api http://api:8000;
    proxy_pass $api$request_uri;
    proxy_http_version 1.1;
    proxy_set_header Host $http_host;
    proxy_buffering off;
    proxy_read_timeout 270s;
}
location ~ ^/(api|health|mcp|scim|\.well-known)(/|$) {
    set $api http://api:8000;
    proxy_pass $api$request_uri;
    proxy_http_version 1.1;
    proxy_set_header Host $http_host;
    proxy_buffering off;
}
location / {
    try_files $uri /index.html;
}
