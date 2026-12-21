"""Network access of the core (standard library only), including the Windows certificate fallback.

A fresh Windows installation does not have all root certificates in its store; Windows fetches missing roots only when
a program builds a chain through the native verifier (browser, PowerShell). Python's `ssl` reads the store only and fails
with `CERTIFICATE_VERIFY_FAILED`. Fallback: request the same URL once per process through PowerShell, which installs the
root, then retry once."""
import os
import ssl
import subprocess
import urllib.error
import urllib.parse
import urllib.request

_wurzeln_versucht: set[str] = set()


def powershell() -> str:
    """Full path to PowerShell. The launchers reduce PATH to System32 and the Windows directory, so PowerShell (in a
    subfolder of System32) is not found by name."""
    return os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "WindowsPowerShell", "v1.0", "powershell.exe")


def zertifikatsfehler(e: BaseException) -> bool:
    ursache = getattr(e, "reason", e)
    return isinstance(ursache, ssl.SSLCertVerificationError) or "CERTIFICATE_VERIFY_FAILED" in str(e)


def windows_wurzeln_laden(url: str, ausfuehren=subprocess.run) -> bool:
    """Let Windows fetch the root certificates for `url` and for hosts it redirects to (Hugging Face and GitHub serve
    files from other hosts), via PowerShell without shell or window. Windows only, at most once per host name. Returns
    True if the call ran. `ausfuehren` is replaceable for tests."""
    host = urllib.parse.urlparse(url).hostname or ""
    if os.name != "nt" or not host or host in _wurzeln_versucht:
        return False
    _wurzeln_versucht.add(host)
    ziel = url.replace("'", "%27")
    befehl = [powershell(), "-NoProfile", "-NonInteractive", "-Command", "$ProgressPreference='SilentlyContinue'; "
              f"foreach ($u in 'https://{host}/', '{ziel}') {{ try {{ Invoke-WebRequest -UseBasicParsing -Method Head -TimeoutSec 60 $u | Out-Null }} catch {{ }} }}"]
    try:
        ausfuehren(befehl, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120,
                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return False
    return True


def oeffnen(req, timeout: float = 60):
    """`urllib.request.urlopen` with the Windows fallback for missing root certificates. On Windows each call uses a
    fresh SSL context, since `urlopen` caches its context per process and would never see newly installed roots."""
    def versuch():
        return urllib.request.urlopen(req, timeout=timeout, context=ssl.create_default_context() if os.name == "nt" else None)
    try:
        return versuch()
    except urllib.error.URLError as e:
        url = req if isinstance(req, str) else req.full_url
        if zertifikatsfehler(e) and windows_wurzeln_laden(url):
            return versuch()
        raise
