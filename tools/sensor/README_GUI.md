# Memasang GUI sensor RN-D39

GUI menampilkan status layanan, alarm dalam bentuk kalimat, dan 60 penilaian terakhir. GUI hanya membaca `scores.jsonl` dan `alerts.jsonl`. Model, adapter, dan Suricata tidak diubah. GUI bisa dipasang sebelum atau sesudah update R3.

## 1. Tentukan IP management

```bash
ip -br -4 addr
```

Pakai IP yang biasa dipakai untuk SSH ke VM. Di panduan sebelumnya alamatnya `192.168.1.66`, jadi IP baru seperti `10.0.0.1` tidak wajib. Jangan memakai `ens192` karena itu jalur mirror.

## 2. Pasang

Salin arsip dari laptop, lalu masuk ke VM:

```bash
scp carpet-gui-rn-d39.tar.gz zaki@192.168.1.66:~/
ssh zaki@192.168.1.66
tar -xzf carpet-gui-rn-d39.tar.gz
cd carpet-gui-rn-d39
sudo bash install_gui.sh 192.168.1.66
```

Di akhir muncul alamat, username `admin`, dan password acak. Paket tidak membutuhkan internet atau image Docker baru.

## 3. Buka

Buka `https://192.168.1.66` dari laptop di jaringan yang sama. Browser memberi peringatan karena sertifikat dibuat sendiri oleh VM. Pilih **Advanced**, lalu **Proceed**, kemudian login.

## 4. Membaca hasil

| Tampilan | Arti |
|---|---|
| Terindikasi carpet bombing | Skor mencapai ambang dan riwayat subnet sudah cukup |
| Tidak ada alarm | Riwayat cukup, skor di bawah ambang |
| Belum dapat dinilai | Riwayat belum cukup, jadi alarm ditahan |
| Data lama | Penilaian terakhir dicatat lebih dari 10 menit lalu |

- Jumlah host tujuan adalah yang **terlihat sensor** dalam 60 detik, termasuk trafik normal. Angkanya bisa lebih kecil dari target rancangan. Itu juga bukan jumlah penyerang.
- Hasil baru muncul setelah jendela 60 detik selesai ditambah masa tunggu 120 detik. GUI tidak membuat deteksi lebih cepat.
- Skor tanggal 22 Desember kemungkinan mencatat paket dan flow dua kali lipat, karena flow ditulis ganda oleh Suricata saat itu.
- Hasil adalah indikasi model, bukan kepastian serangan.

## 5. Jika bermasalah

| Gejala | Tindakan |
|---|---|
| Halaman tidak terbuka | `sudo systemctl status carpet-gui --no-pager`, lalu cek firewall dengan `sudo ufw status` |
| UFW aktif | `sudo ufw allow from 192.168.1.0/24 to any port 443 proto tcp` |
| Lupa password | `sudo cat /etc/carpet-gui/password` |
| Riwayat kosong atau lama | Pastikan `carpet-eve` aktif dan trafik mirror masuk |
| IP VM berubah | Jalankan ulang `install_gui.sh` dengan IP baru |

GUI ini untuk jaringan lab. Jangan dibuka ke internet.

## 6. Hapus

```bash
sudo systemctl disable --now carpet-gui
sudo rm -r /opt/carpet-gui /etc/carpet-gui /etc/systemd/system/carpet-gui.service
sudo systemctl daemon-reload
```

Data skor dan alarm tidak ikut terhapus.
