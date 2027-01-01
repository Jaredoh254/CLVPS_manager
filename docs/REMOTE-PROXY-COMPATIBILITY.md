# Remote HTTP proxy compatibility

CLVPS SSH TLS supports direct connections and compatible third-party HTTP CONNECT proxies. It does not hardcode a proxy provider or remote proxy hostname. Users can select different proxy endpoints in their client without changing the VPS configuration.

## Keep the connection values separate

- **Remote proxy endpoint:** the HTTP proxy host and port supplied by the proxy provider. This belongs in the client's remote-proxy settings.
- **SSH destination:** the CLVPS VPS hostname or IP and public TCP port `443`.
- **TLS SNI:** the hostname sent in the TLS ClientHello. The CLVPS router sends every SNI to SSH TLS except the reserved VLESS REALITY SNI `www.microsoft.com`, which remains routed to Xray.

The normal HTTP CONNECT flow is:

1. The client connects to the selected remote HTTP proxy endpoint.
2. The client asks it to open a TCP tunnel to the CLVPS SSH destination on port `443`.
3. After CONNECT succeeds, the client starts TLS through that tunnel and sends its chosen SNI.
4. HAProxy routes the TLS stream to Stunnel and then Dropbear 2019.78, unless the SNI is the reserved VLESS REALITY SNI.

The proxy endpoint is not the SSH destination or TLS SNI. Do not substitute the proxy host for either value unless the proxy provider explicitly documents a separate supported mode.

## Certificate verification

The router accepts arbitrary SNI for SSH routing, but the server still presents the certificate configured during SSH TLS setup. If the client verifies certificates and checks the hostname, the chosen SNI must be covered by that certificate. For ordinary verified connections, use the certificate hostname. A different SNI can be routed to SSH, but hostname verification will fail unless the certificate also covers it. Avoid disabling certificate verification unless you understand the security risk.

The reserved SNI `www.microsoft.com` is routed to VLESS REALITY, not SSH. Choose another SNI for SSH if you need to preserve the REALITY service on port 443.

## Client settings

For direct mode, disable the remote-proxy setting and connect to the VPS destination on port `443` with TLS enabled.

For remote-proxy mode, enter the proxy host, port, authentication (if required), and provider-specific CONNECT/payload settings supplied by that provider. Set the SSH destination to the CLVPS VPS and use an SNI covered by the installed certificate when certificate verification is enabled.

Do not copy a payload or port from one provider to another. Providers differ in supported ports, authentication, CONNECT behavior, and payload requirements. Use only settings supplied by the provider and permitted by its service.

## Compatibility limits

- CLVPS does not maintain a proxy-provider allowlist or force connections through one named proxy.
- A remote proxy must support TCP tunnelling with HTTP CONNECT to the VPS destination on port `443` and pass TLS through without terminating or rewriting it.
- A proxy that only serves ordinary web requests, blocks CONNECT, blocks destination port `443`, intercepts TLS, or requires an incompatible payload will not work for SSH TLS.
- A proxy hostname being reachable in a browser does not prove that it offers a compatible CONNECT service.
- Universal SNI routing does not make an unrelated hostname valid for the installed certificate and does not make every third-party proxy compatible.
- A successful local listener or TLS handshake check does not prove that a particular third-party proxy allows the tunnel or that SSH authentication succeeds.

## Troubleshooting

If direct SSH TLS works but a selected remote proxy fails, keep the VPS configuration unchanged and check the proxy provider's exact host, port, authentication, CONNECT/payload instructions, and whether it permits CONNECT to the VPS destination on port `443`. Test another provider that explicitly supports HTTP CONNECT. The TLS SNI is used for routing and certificate validation; it is not the remote proxy endpoint.
