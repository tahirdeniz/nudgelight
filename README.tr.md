<p align="center">
  <img src="docs/hero.svg" width="100%" alt="Bir klavye ve görev çubuğu. Claude çalışırken klavye mavi, kartta o anki adım yazıyor. Claude soru sorunca ikisi de turuncuya dönüyor ve kartta soru görünüyor. Bitince ikisi de yeşil.">
</p>

<p align="center"><a href="README.md">English</a></p>

Yapay zekâya bir iş verip başka şeye dönüyorsun. On dakika sonra bakıyorsun ki dokuz dakikadır küçücük bir soruyla seni bekliyormuş.

**Nudgelight bunu anında söyler.** Elinin altındaki klavye turuncuya döner, görev çubuğundaki kartta sorunun kendisi yazar. Claude Code, Codex, Antigravity ve Gemini CLI ile, hepsi aynı anda çalışırken de.

## Ne görürsün?

| Işık | Anlamı |
|---|---|
| 🔵 Yapay zekânın rengi | Çalışıyor. Claude mavi, Codex pembe, Antigravity camgöbeği, Gemini mor. |
| 🟠 **Turuncu** | Seni bekliyor: bir soru ya da izin. Üç dakikadan sonra nefesi hızlanır. |
| 🟢 Yeşil, 10 saniye | Bitti. |
| ⚪ Beyaz | Çalışan yok. |

Işık yavaşça nefes alır ve hiç %40'ın altına inmez, harfler her an okunur.

<p align="center"><img src="docs/taskbar.png" width="470" alt="Görev çubuğunda üç kart: ne yaptığı, ne sorduğu ve ne çıktığı."></p>

Windows'ta görev çubuğundaki kart bunu yazıyla da söyler: ne yaptığını ve planının neresinde olduğunu, ne sorduğunu, bitince ne çıktığını. Üstüne gelince hepsini okursun, **tıklayınca o oturum açılır.** Kartlar Türkçe Windows'ta Türkçedir.

## Kurulum

```
pip install git+https://github.com/tahirdeniz/nudgelight
nudgelight demo
nudgelight install claude
```

`demo` bütün durumları ışıklarında gösterir. `install` bir yapay zekâyı bağlar: `claude`, `codex`, `antigravity` ya da `gemini`. Codex'te bir kez `/hooks` yazıp yeni kancaya güven vermen gerekir. Terminal `nudgelight` komutunu bulamazsa `python -m nudgelight` yaz.

Hepsi bu. Işık, bir yapay zekâ çalışmaya başlayınca kendiliğinden açılır.

## Hangi ışıklar?

- **Birçok markanın klavyesi, faresi ve ışıkları:** [OpenRGB](https://openrgb.org) üzerinden. *SDK Server* sekmesinde *Start Server*'a basman yeterli. Belgelerine göre yazıldı, **gerçek bir cihazda henüz denenmedi.**
- **Logitech G213:** doğrudan. `pip install hidapi` ister.
- **Işıklı klavyen yoksa ya da OpenRGB klavyeni tanımıyorsa:** Windows'ta görev çubuğu kartları yeter.

Tuşlarını tek tek yakabilen klavyelerde <kbd>1</kbd>–<kbd>9</kbd> tuşlarının her biri bir oturumu gösterir.

## Senin için ne yaptılar?

`nudgelight story`, Claude Code'un son 90 gününü tek posterde gösterir: ne kadar çalıştı, seni ne kadar bekledi. Bir gün seçip oynatınca o günün 24 saati 40 saniyede geçer, **klavyen de o günü ışıkla yaşar.** Posterde isim ve yazı yoktur, paylaşabilirsin.

## Verilerin sende kalır

Hiçbir şey bilgisayarından çıkmaz. Senin yazdıkların hiç kaydedilmez. Kart için yalnız son satır, planın adımları ve oturumun klasörü tutulur. Bunlar `~/.nudgelight` klasöründedir ve her yeni satır eskisinin yerine geçer.

## Yardım edebilirsin

Renkli ışıklı bir klavyen varsa `nudgelight demo` çalıştırıp [ne olduğunu yaz](https://github.com/tahirdeniz/nudgelight/issues/new). Şu an projeye en çok bu yarar. Ayrıntıların tamamı [İngilizce sayfada](README.md).

[MIT](LICENSE) lisanslıdır.
