# Remote HTTP proxy compatibility

CLVPS SSH TLS is designed to work both directly and through compatible third-party HTTP proxies. The server does not maintain a proxy-provider allowlist and does not hardcode a remote proxy hostname. A user may choose a different remote proxy endpoint in their client for each connection.

## Connection roles

Keep these three values separate:

- **Remote proxy endpoint:** the HTTP proxy host and port supplied by the proxy provider (for example, a provider may supply a host such as `wispman.net`). This is entered in the client's HTTP/remote-proxy settings.
- **SSH destination:** the CLVPS server hostname, for this deployment `jared.jaredplanb.online`, port `443`.
- **TLS SNI:** `jared.jaredplanb.online`. This must remain the hostname covered by the server certificate and the HAProxy SSH-TLS routing rule.

The expected HTTP CONNECT flow is:

1. The client connects to the selected remote HTTP proxy endpoint.
2. The client asks that proxy to open a tunnel to `jared.jaredplanb.online:443` using HTTP CONNECT.
3. Once the proxy confirms the tunnel, the client starts TLS with SNI `jared.jaredplanb.online`.
4. CLVPS HAProxy routes that TLS connection to Stunnel and then Dropbear 2019.78.

The proxy endpoint is not the TLS SNI and should not replace the SSH destination.

## Client settings

For direct mode, leave the remote-proxy setting disabled and connect to the SSH destination directly.

For remote-proxy mode, enter the proxy host, port, authentication (if required), and provider-specific CONNECT/payload settings supplied by that provider. Keep the SSH destination and TLS SNI set to the CLVPS hostname above, with SSH port `443` and TLS enabled.

Do not copy a payload or port from one proxy provider to another. Providers differ in supported ports, authentication, CONNECT behavior, and payload requirements. Use only settings supplied by the provider and permitted by its service.

## Compatibility limits

- CLVPS does not force traffic through one named proxy and does not inspect or restrict the client's source proxy provider.
- A remote proxy must support TCP tunnelling with HTTP CONNECT to the SSH destination on port 443 and must pass the TLS handshake through without terminating or rewriting it.
- A proxy that only serves ordinary web requests, blocks CONNECT, blocks destination port 443, intercepts TLS, or requires an incompatible payload will not work for SSH TLS.
- A provider's hostname being reachable in a browser does not prove that it offers a compatible CONNECT proxy.
- A successful local listener check proves the VPS services are listening; it does not prove that a particular third-party proxy allows the tunnel.

## Troubleshooting

If direct SSH TLS works but a selected remote proxy fails, keep the VPS configuration unchanged and check the proxy provider's exact host, port, authentication, CONNECT/payload instructions, and whether it permits CONNECT to `jared.jaredplanb.online:443`. Test another provider that explicitly supports HTTP CONNECT. Do not change the server's SNI rule to the remote proxy hostname: the SNI must continue to match the CLVPS certificate hostname.
