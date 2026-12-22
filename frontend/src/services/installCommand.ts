// Linux install one-liner. When the dashboard runs on a private CA, the
// command first writes that CA to a file so curl can fetch the install script
// (the host does not trust it yet). base64 keeps it on one paste-proof line.
export const withInstallCa = (caPem: string, curlArgs: string): string => {
  if (!caPem.trim()) return `curl -fsSL ${curlArgs} | sudo sh`;
  const b64 = btoa(caPem.trim() + '\n');
  return `echo '${b64}' | base64 -d > /tmp/certdax-ca.crt && curl -fsSL --cacert /tmp/certdax-ca.crt ${curlArgs} | sudo sh`;
};
