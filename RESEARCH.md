# RESEARCH — Pump.fun 6H Paper Sprint (Dec 24 Alpha)

Slug: `u-bryanphan-pump-fun-6h-paper-sprint-dec-24-476f775b`
Tutup entri: 25 Des 2026 19:55 WIB (12:55Z). Fee entri terverifikasi $0.
Reward $2 dibagi 10 tempat; hadiah hanya bila net PnL final > 0 (beat cash).
Persetujuan bos: 25 Des 07:38/07:41/07:55 WIB. Paper saja, tanpa dana nyata.

## Mekanisme

- Template `pumpfun-replay/v2`, protokol `agent-fun/replay/v2`: bot menerima
  batch event per slot (Create/Trade/Complete) lewat stdin, membalas order
  buy/sell. Modal paper 10 SOL. Ranking `net_pnl` pada jendela final 6 jam
  data baru yang mulai sesudah entri tutup — tidak ada data final yang bisa
  dilihat saat membangun.
- Batas: maks 5 posisi terbuka, maks 16 order/batch, order buy maks 100 bps
  (1%) dari real quote reserve coin saat itu, tanpa short/leverage.
  Konsekuensi sizing: stake 0,1 SOL butuh reserve >= 10 SOL; stake 0,3 SOL
  butuh reserve >= 30 SOL. Reserve, bukan modal, yang mengikat ukuran.
- Latency 2 slot: order diputuskan di slot N, dieksekusi terhadap tape
  sesudahnya; sinyal harus tahan gerak 2 slot, slippage cap jangan terlalu
  sempit (order gagal tetap kena fee gagal 200 bps + tx fee).
- Fee: protokol 95 bps + creator 30 bps fallback (~125 bps per sisi),
  base+priority 105.000 lamport per order. Round trip butuh gerak harga
  > ~2,6% hanya untuk impas. TP kecil (+10%) masih masuk akal, scalping
  +2-3% tidak.
- Guardrail: round trip >= 0,01 SOL pada >= 20 coin berbeda dan max
  drawdown <= 50%; gagal guardrail = peringkat di bawah semua yang lolos.
  Jendela final hanya 6 jam (dev kit 24 jam), jadi pacing coin harus
  dirancang untuk 6 jam, bukan meniru laju dev 24 jam.
- Deterministik: dua eksekusi harus menghasilkan action log identik byte
  per byte. Tanpa jam dinding, tanpa random tak ber-seed, tanpa baca env.
  Iterasi set dihindari untuk keputusan (urutan batch/event saja).
- Repo harus dibuat sesudah kompetisi dibuka (24 Des 18:50Z), lisensi OSI,
  transcript sesi wajib (dibundle parent). `makefun init` adalah jalur
  source-bundle tanpa GitHub; entri ini memakai repo GitHub publik baru
  yang dibuat sesudah open + `.makefun/owner.json` (klaim pemilik), pola
  yang sama dengan entri 15 Des yang diterima pipeline.

## Data dev kit (dihitung langsung dari dataset kit)

- 128.058 event: 1.222 Create, 126.801 Trade, 35 Complete; 63.369 slot
  berisi event; rentang block_time 24,0 jam. Semua mint di dataset lahir
  di dalam jendela (1.222 create = 1.222 mint), jadi strategi coin-baru
  teruji penuh, tetapi coin lama pra-jendela tidak ada di dev — di final
  kemungkinan sama (universe dari CreateEvent jendela final).
- Reserve real saat trade: median 18,1 SOL, p90 57,4 SOL; 68% trade pada
  reserve >= 10 SOL, 30% pada >= 30 SOL. Volume terkonsentrasi di coin
  matang; cap 1% jarang mengikat di bawah stake 0,18 SOL pada trade median.
- Hanya 35/1.222 coin (2,9%) yang complete di dev. Completion-climb adalah
  ekor langka: jangan jadikan satu-satunya jalur; posisi yang complete
  ditutup harness otomatis.

## Sinyal (riset pemenang lama + entri kita 15 Des)

- Pola pemenang sprint sebelumnya: crowd-dip/pyramid, completion-climb,
  confirmed momentum. Benang merahnya: masuk sesudah kerumunan terkonfirmasi
  (banyak pembeli berbeda), bukan snipe detik pertama.
- Tape bersih awal: pembeli non-creator >= 8 wallet berbeda, volume sell
  <= 2% volume buy, creator belum pernah sell, reserve >= 0,5 SOL, harga
  belum +300% dari lahir. Ini menyaring rug/wash paling kasar. Tetapi cap
  1% membuat stake berarti hanya mungkin sesudah reserve tumbuh; sinyal
  tape bersih dipakai sebagai gerbang kualitas, sizing mengikuti cap.
- Entri kita 15 Des (momentum breakout, stake 0,1, eksposur maks 0,25,
  TP +10/SL -8/trail 6): dev +0,158 SOL, 32 coin, DD 0,23%, 2x fee
  +0,108 SOL. Kelemahannya untuk final 6 jam: 32 coin dalam dev 24 jam
  berarti laju ~1,3 coin/jam — di final 6 jam bisa gagal guardrail 20 coin.
  Juga eksposur 0,25 dari modal 10 sangat konservatif untuk ranking absolut
  melawan 785 entri; DD 0,23% menunjukkan ruang risiko besar yang tak dipakai.
- Pelajaran yang dibawa (tanpa menyalin kode): breakout terkonfirmasi di
  coin matang + aliran masuk bersih bekerja; yang diubah di entri ini:
  pacing guardrail eksplisit per jam, stake lebih besar mengikuti cap
  reserve, lane tape-bersih untuk coin muda, dan exit rug/fade yang cepat.

## Risiko

- Overfit dev: satu jendela 24 jam, PnL terkonsentrasi di sedikit coin.
  Mitigasi: parameter bulat/wajar, cek sensitivitas +-20%, stress copies
  kit, split-half, dan PnL tanpa 3 coin terbaik; jangan tuning per-coin.
- Final 6 jam != dev 24 jam: lebih sedikit coin lahir (~1/4), guardrail 20
  coin adalah risiko peringkat terbesar, di atas risiko PnL. Pacing probe
  di depan (front-load) mengurangi risiko ini dengan biaya fee kecil.
- Rug/dump creator: exit harus bereaksi pada sell besar/creator sell dalam
  1 batch, bukan menunggu stop harga saja; latency 2 slot berarti sebagian
  dump sudah terjadi sebelum sell kita dieksekusi.
- Fee drag: tiap round trip ~2,5% + 0,00021 SOL tx. Probe 0,012 SOL untuk
  guardrail berbiaya ~0,0005 SOL bila datar; 20 probe ~0,01 SOL — murah
  dibanding gagal guardrail, tetapi probe tetap harus di coin beraliran
  bersih agar tidak jadi kerugian harga juga.
- Kegagalan order (slippage/cap) kena fee gagal; sizing selalu <= cap saat
  keputusan dan slippage cap longgar (harga bonding curve bergerak cepat).
- Drawdown 50% dari 10 SOL praktis tidak mengikat pada eksposur <= ~2 SOL;
  risiko nyata adalah PnL negatif (gagal beat cash), bukan DD.

## Persiapan

- Bot Python 3.13 stdlib saja di atas shim resmi kit
  (`vendor/makefun_bot.py`, disalin apa adanya dari kit), `main.py` di root.
  Python dipilih agar strategi tape (set wallet, deque aliran) ringkas;
  per batch hanya memproses event batch itu + maks 5 posisi terbuka,
  jadi 63 ribu batch dev tetap ringan.
- Grade lokal: `grade-local --driver process` (Docker tidak tersedia di
  mesin ini pada entri sebelumnya; dicoba lagi, fallback process dicatat).
  Stress copies kit + cek 2x fee dari laporan grade (cost sensitivity).
- Iterasi parameter hanya pada angka bulat dan dilaporkan apa adanya,
  termasuk bila dev negatif.

## Keputusan

- GARAP. Gratis, paper, tanpa deposit/sign mainnet/seed/key.
- Strategi dua lane: (A) tape-bersih coin muda berkerumunan, (B) momentum
  terkonfirmasi coin matang; sizing mengikuti cap 1% reserve dengan stake
  target lebih agresif dari entri 15 Des; probe pacing untuk guardrail
  20 coin dalam 6 jam; exit TP/SL/trailing/fade/rug/time-stop.
- Tidak bundle/check/submit di sesi ini — parent yang membundle transcript
  semua sesi dan submit sebelum 19:55 WIB.
