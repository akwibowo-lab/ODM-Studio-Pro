"""
Utilitas bersama untuk skrip pascapemrosesan yang berjalan di dalam container ODM.
Kompatibel dengan Python 3.8 hingga Python 3.12 dan hanya memakai pustaka standar.
"""

import codecs
import contextlib
import json
import os
import shutil
import signal
import subprocess
import sys

_PROSES_AKTIF = None


def _tangani_sigterm(signum, frame):
    """Menghentikan proses anak aktif saat SIGTERM diterima lalu keluar dengan kode 143."""
    proc = _PROSES_AKTIF
    if proc is not None:
        try:
            proc.terminate()
        except Exception:
            pass
    raise SystemExit(143)


def info(msg):
    """Menampilkan pesan informasi ke stdout dengan flush segera."""
    print(str(msg), flush=True)


def galat(msg):
    """Menampilkan pesan kesalahan berawalan [ERROR] lalu keluar dengan kode 1."""
    print("[ERROR] {}".format(msg), flush=True)
    sys.exit(1)


def baca_params():
    """
    Memasang penangan SIGTERM agar proses berhenti bersih saat dihentikan Docker,
    lalu membaca parameter JSON dari argumen pertama baris perintah (sys.argv[1]).
    """
    if hasattr(signal, "SIGTERM"):
        try:
            signal.signal(signal.SIGTERM, _tangani_sigterm)
        except (ValueError, OSError):
            pass

    if len(sys.argv) < 2:
        galat("Argumen parameter JSON tidak ditemukan.")
    try:
        data = json.loads(sys.argv[1])
    except Exception as exc:
        galat("Gagal membaca parameter JSON: {}".format(exc))
    if not isinstance(data, dict):
        galat("Parameter JSON harus berupa objek.")
    return data


def jalankan(args):
    """
    Menjalankan perintah dalam bentuk daftar argumen tanpa shell,
    mengalirkan keluaran stdout/stderr baris demi baris termasuk progres berkarakter \\r,
    memastikan proses anak dimatikan dan dipanen pada pengecualian apa pun,
    lalu memanggil galat() bila kode keluar bukan nol.
    """
    global _PROSES_AKTIF

    if not isinstance(args, (list, tuple)) or not args:
        galat("Argumen perintah harus berupa daftar yang tidak kosong.")

    cmd = [str(item) for item in args]
    try:
        proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            shell=False,
        )
    except OSError as exc:
        galat("Gagal menjalankan perintah '{}': {}".format(cmd[0], exc))

    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
    buf = []
    pending_cr = False

    def _kirim_baris():
        baris = "".join(buf).strip()
        buf.clear()
        if baris:
            info(baris)

    stream = proc.stdout
    _PROSES_AKTIF = proc
    try:
        try:
            if stream is not None:
                read_fn = getattr(stream, "read1", stream.read)
                while True:
                    chunk = read_fn(4096)
                    if not chunk:
                        break
                    if isinstance(chunk, str):
                        teks = chunk
                    else:
                        teks = decoder.decode(chunk, final=False)
                    for ch in teks:
                        if pending_cr:
                            pending_cr = False
                            if ch == "\n":
                                continue
                        if ch == "\r":
                            _kirim_baris()
                            pending_cr = True
                        elif ch == "\n":
                            _kirim_baris()
                        else:
                            buf.append(ch)

                sisa = decoder.decode(b"", final=True)
                for ch in sisa:
                    if pending_cr:
                        pending_cr = False
                        if ch == "\n":
                            continue
                    if ch == "\r" or ch == "\n":
                        _kirim_baris()
                    else:
                        buf.append(ch)
                _kirim_baris()
        finally:
            if stream is not None:
                try:
                    stream.close()
                except Exception:
                    pass

        kode = proc.wait()
    except BaseException:
        try:
            proc.kill()
        except Exception:
            pass
        try:
            proc.wait()
        except Exception:
            pass
        raise
    finally:
        if _PROSES_AKTIF is proc:
            _PROSES_AKTIF = None

    if kode != 0:
        galat("Perintah gagal dengan kode {}: {}".format(kode, " ".join(cmd)))


@contextlib.contextmanager
def hasil_sementara(folder_akhir):
    """
    Context manager yang membersihkan semua folder sisa .tmp_* di folder_akhir,
    lalu menyiapkan folder sementara .tmp_<pid>. Bila blok selesai tanpa pengecualian,
    semua berkas dipindahkan ke folder_akhir memakai os.replace. Bila terjadi pengecualian
    (termasuk SystemExit), tidak ada berkas yang dipindahkan. Folder sementara selalu dihapus.
    """
    os.makedirs(folder_akhir, exist_ok=True)
    for nama in os.listdir(folder_akhir):
        if nama.startswith(".tmp_"):
            jalur_lama = os.path.join(folder_akhir, nama)
            if os.path.isdir(jalur_lama) and not os.path.islink(jalur_lama):
                shutil.rmtree(jalur_lama, ignore_errors=True)

    tmp_dir = os.path.join(folder_akhir, ".tmp_{}".format(os.getpid()))
    if os.path.exists(tmp_dir):
        shutil.rmtree(tmp_dir)
    os.makedirs(tmp_dir)

    berhasil = False
    try:
        yield tmp_dir
        berhasil = True
    finally:
        try:
            if berhasil and os.path.isdir(tmp_dir):
                for nama in os.listdir(tmp_dir):
                    sumber = os.path.join(tmp_dir, nama)
                    tujuan = os.path.join(folder_akhir, nama)
                    if os.path.isfile(sumber) or os.path.islink(sumber):
                        os.replace(sumber, tujuan)
                    elif os.path.isdir(sumber):
                        if os.path.exists(tujuan):
                            shutil.rmtree(tujuan)
                        os.replace(sumber, tujuan)
        finally:
            if os.path.exists(tmp_dir):
                shutil.rmtree(tmp_dir, ignore_errors=True)
