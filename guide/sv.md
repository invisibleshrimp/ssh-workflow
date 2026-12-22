# SSH Workflow · Användarguide

[English](en.md) · Öppna **?** eller tryck **F1** i huvudfönstret för hjälp offline.

1. [Kom igång](#kom-igång)
2. [Anslut en server](#anslut-en-server)
3. [Inloggning och hoppservrar](#inloggning-och-hoppservrar)
4. [Ordna och sök](#ordna-och-sök)
5. [Arbeta i terminalen](#arbeta-i-terminalen)
6. [Bläddra i filer](#bläddra-i-filer)
7. [Ladda ned och skapa ZIP](#ladda-ned-och-skapa-zip)
8. [Ladda upp och använd WinSCP](#ladda-upp-och-använd-winscp)
9. [Skapa en arbetsbok](#skapa-en-arbetsbok)
10. [Välj rätt servrar](#välj-rätt-servrar)
11. [Förväntningar och tester](#förväntningar-och-tester)
12. [Bygg en snabbåtgärd](#bygg-en-snabbåtgärd)
13. [Fälttyper och val](#fälttyper-och-val)
14. [Generera lösenord](#generera-lösenord)
15. [Granska och bekräfta](#granska-och-bekräfta)
16. [Resultat och historik](#resultat-och-historik)
17. [Inställningar och flytt](#inställningar-och-flytt)
18. [Felsökning](#felsökning)
19. [Kortkommandon](#kortkommandon)

## Kom igång

![Servrar · Arbetsböcker · Snabbåtgärder · Kontroller · Resultat · Öppna terminal](images/start-sv.png)

### Hitta rätt i huvudfönstret
1. Starta **SSHWorkflow.exe**. Till vänster finns tre flikar. Under **Servrar** väljer du vart du vill ansluta. Under **Arbetsböcker** finns följder av kommandon. Under **Snabbåtgärder** finns återanvändbara skript med formulär.
2. Börja med **Servrar → +**. Spara en profil, markera den och öppna en terminal med **Ctrl+T**. Nästa avsnitt går igenom anslutningen från början.
3. För en återkommande kontroll väljer du en arbetsbok. Läs kommandona under **Kontroller**. Efter körningen hittar du svaren under **Resultat**. Terminaler öppnas i egna flikar.

### Så använder du guiden

Öppna **?** bredvid kugghjulet eller tryck **F1** i huvudfönstret. Sök på ett ord, exempelvis **ZIP**, och välj ett avsnitt. **Ctrl+F** fokuserar sökningen. **Esc** rensar sökningen eller stänger guiden. I terminalen går F1 till servern.

> Bilderna är förenklade exempel. Använd egna serveruppgifter. Du kan läsa guiden bredvid appen medan du följer stegen.

## Anslut en server

![Ny server · Profilnamn · Värdadress · Port · Testa anslutning · Spara](images/server-sv.png)

### Skapa eller importera en profil
1. Öppna **Servrar** och klicka på **+**. Ge profilen ett namn du känner igen. Ange serverns adress, port och ditt användarnamn. Använd porten som administratören angett, ofta **22**.
2. Välj en SSH-nyckelfil om du använder nyckel. För lösenordsinloggning kan du ange lösenordet i dialogen. Ska du gå via en annan dator väljer du den under **Hoppserver**.
3. Klicka på **Testa anslutning**. Vid första anslutningen jämför du värdnyckelns fingeravtryck med det du fått från administratören. Avbryt om uppgifterna inte stämmer. Välj **Spara** efter ett lyckat test.
4. Dubbelklicka på profilen. När du ser skalets prompt är terminalen klar. På en Unix-server kan du skriva `pwd` och trycka på Enter för att se aktuell mapp.

### Har du redan profiler?

Välj filikonen **Importera serverprofiler** och öppna en JSON- eller JSONC-fil. Kontrollera adresser och sökvägar till nycklar efter importen. Högerklicka på en profil och välj **Redigera…** för att ändra uppgifterna.

### Skapa en liknande profil

Högerklicka på profilen och välj **Duplicera…**. Ange nytt profilnamn, kontrollera värdadress och inloggning och testa anslutningen före sparning.

## Inloggning och hoppservrar

![Din dator · Hoppserver · Målserver · Testa anslutning · Ansluten · Koppla från](images/access-sv.png)

### Spara eller byta SSH-lösenord
1. Högerklicka på servern och välj **Lösenord…**. Spara, byt eller ta bort den lokala uppgiften i Windows autentiseringshanterare. Detta ändrar inte lösenordet på servern.
2. Om appen frågar efter en engångskod eller nyckelns lösenfras anger du den vid inloggningen. Spara aldrig en engångskod som profilens lösenord.

### Nå en intern server via ett mellanled
1. Skapa först profilen för hoppservern. Testa och spara den. Redigera sedan målservern och välj den första profilen som **Hoppserver**.
2. Välj **Testa anslutning** på målservern. Appen testar varje steg i ordning. Om ett steg misslyckas, rätta den profilen innan du fortsätter.
3. Terminaler och filvyer kan dela inloggning. För att avsluta väljer du **Koppla från** på servern. Under **Inställningar → Anslutningar** kan du koppla från alla hållna anslutningar.

## Ordna och sök

![Servrar · Ny mapp · Kategori · Alla kategorier · Kommandopalett · Öppna](images/organize-sv.png)

### Hitta en server eller en åtgärd
1. Tryck **Ctrl+K** från Kontroller eller Resultat. Skriv ett namn eller en adress. Varje flik behåller sin egen sökning. I arbetsböcker söker du även i den öppna bokens celler. **Esc** rensar sökfältet.
2. Tryck **Ctrl+Skift+P** för kommandopaletten. Skriv exempelvis **SFTP** och en del av profilnamnet. Välj med pilarna och tryck Enter. En terminal eller filvy ansluter direkt. En arbetsbok eller åtgärd öppnas för granskning.

### Favoriter och senast använda

Högerklicka på en server, arbetsbok eller snabbåtgärd och välj **Lägg till i favoriter**. **Favoriter** och **Senaste** gäller den aktiva fliken. En server öppnar en terminal direkt. Böcker och åtgärder öppnas för granskning.

Servermarkeringar finns kvar när du söker. **Visa dolda** rensar sökningen. **Avmarkera alla** tar även bort dolda markeringar. Kontrollera vilka dolda servrar som ingår när du bekräftar körningen.

### Gruppera och känna igen objekt
1. Välj **Ny mapp** under Servrar och ge den ett namn. Dra profiler till mappen. Kontrollera ärvda inloggningsuppgifter efter en flytt.
2. Högerklicka på en arbetsbok eller snabbåtgärd och välj **Kategori…**. Välj eller skriv ett namn. Använd listan under flikarna för att filtrera. Välj **Alla kategorier** för att återställa listan.
3. Öppna **Redigera… → Ikon** för att byta symbol och färg eller välja en egen bild. Spara för att se ändringen i sidopanelen.

## Arbeta i terminalen

![Terminal · Kopiera · Klistra in · Lossa · Anslut igen · Koppla från](images/terminal-sv.png)

### Kopiera, klistra in och bläddra
1. Dubbelklicka på en server för en ny flik. Kontrollera flikens namn innan du skriver. Kommandon i terminalen skickas till den aktiva servern utan appens kördialog.
2. Markera text och släpp musknappen för att kopiera. Högerklicka för att klistra in. Du kan också använda **Ctrl+Skift+C** och **Ctrl+Skift+V**. Granska flera rader innan du godkänner inklistringen.
3. Bläddra med mushjulet. **Skift+högerklick** öppnar terminalmenyn. Under **Terminalinställningar…** kan du ändra musbeteende, typsnitt, färgschema, markör och historiklängd.

### Flytta eller avsluta sessionen

Välj **Lossa** för ett eget fönster. **Fäst i appen** eller stäng det lossade fönstret för att gå tillbaka. Sessionen fortsätter. Använd **Koppla från** för att avsluta den. Efter ett avbrott kan du välja **Anslut igen** i samma flik.

## Bläddra i filer

![Servermapp · Bokmärken · Visa dolda · Förhandsgranska · Kopiera fullständig sökväg · Ta bort fil…](images/files-sv.png)

### Öppna filöverföring via SFTP
1. Högerklicka på en profil och välj **Öppna filöverföring**. Filerna i fönstret ligger på servern. Dubbelklicka på en mapp, klicka på en del av sökvägen eller skriv en sökväg i **Servermapp** och tryck Enter.
2. Klicka på **Namn**, **Storlek** eller **Ändrad** för att sortera. Klicka igen för omvänd ordning. **Visa dolda** tar med namn som börjar med punkt.
3. Öppna **Bokmärken → Bokmärk mappen**. Nästa gång hittar du sökvägen under Bokmärken på samma server.

### Läsa, kopiera eller ta bort

Högerklicka på en vanlig fil. Välj **Förhandsgranska** för att läsa början av en textfil eller logg, upp till 256 KiB. **Kopiera fullständig sökväg** kopierar adressen till filen.

> **Ta bort fil…** eller Delete gäller en vanlig fil åt gången. Kontrollera servern och hela sökvägen. Om du bekräftar raderas filen permanent från servern.

## Ladda ned och skapa ZIP

![Markera alla filer · Avmarkera · 2 filer markerade · Ladda ned… · Ladda ned som ZIP… · Ladda upp…](images/zip-sv.png)

### Hämta flera filer på en gång
1. Öppna **Filöverföring** och gå till rätt mapp. Klicka i rutorna framför filerna. Du kan även hålla Ctrl för enskilda rader eller Skift för ett intervall.
2. **Ctrl+A** väljer alla synliga filer i mappen. **Esc** rensar urvalet. Kontrollera antal och storlek längst ned. Avmarkera mappar om knapparna är grå.
3. För separata filer väljer du **Ladda ned…** och en lokal målmapp. Om ett filnamn redan används, välj en annan mapp. För en enda fil väljer du filnamn direkt.
4. För ett arkiv väljer du **Ladda ned som ZIP…** och sparar exempelvis `rapporter.zip`. Vänta tills överföringen är klar. Öppna arkivet i Utforskaren och kontrollera innehållet.

> Appen skapar ZIP-filen lokalt under överföringen. Ett avbrott tar bort det ofullständiga arkivet. Separata filer som redan har hämtats ligger kvar.

## Ladda upp och använd WinSCP

![Utforskaren · Ladda upp… · Filöverföring · Pausa · Avbryt · Fortsätt](images/upload-sv.png)

### Från datorn till servern
1. Öppna målmappen i filvyn. Dra filer från Utforskaren till fönstret och bekräfta server och mapp. Du kan också välja **Ladda upp…** och markera flera filer.
2. Filerna överförs i kö. Följ hastighet och beräknad tid. **Pausa** stoppar tillfälligt. **Fortsätt** återupptar överföringen. **Avbryt** stoppar även väntande filer.
3. Minimera fönstret för att arbeta vidare. Klicka på filfliken längst ned i appen för att återgå. Om ett namn redan finns på servern, byt namn på den lokala filen eller välj en annan målmapp.

### Använd en extern filklient

Högerklicka på servern och välj **Öppna i WinSCP**. Välj `WinSCP.exe` första gången eller ändra sökvägen under **Inställningar → Anslutningar**. WinSCP kan fråga efter egna inloggningsuppgifter. Håll SSH Workflow öppet när anslutningen använder en tunnel.

## Skapa en arbetsbok

![Arbetsböcker · Ny arbetsbok · Kommando · Text · Kör vald cell · Spara](images/book-sv.png)

### Exempel för en Unix-server
1. Välj **Arbetsböcker → +**. Ge boken namnet **Diskutrymme**. Skriv `df -h` i första kommandocellen. Kommandot visar diskutrymme utan att ändra filer.
2. Välj **+ Text** för en anteckning om vad du ska kontrollera. Lägg till fler kommandon med **+ Kommando**. Du kan ändra celltyp och ordning i redigeraren.
3. Välj **Läsning** som klassificering och klicka på **Spara**. Öppna en befintlig `.sshbook` via **Öppna arbetsbok**. Välj **Spara som…** för en separat kopia.
4. Markera en testserver, välj cellen och klicka på **Kör vald cell**. Granska målet innan du bekräftar. På fliken **Resultat** ska du nu se filsystem, storlek och ledigt utrymme.

> **Kör arbetsbok** kör alla körbara celler som matchar målen. Läs hela boken innan du kör den. Utgå inte från att skalvariabler lever kvar mellan cellerna.

### Välj datum i en cell

Placera markören i en kommandocell och klicka på **Infoga datum**. Ange ett fältnamn och välj **Fråga vid körning** för att välja dag inför varje körning. Exempelvis skriver `echo "{{ssh:date:Start}}"` ut valt datum. Samma fält i flera celler i en arbetsbok fylls i en gång. **Datum och tid** tar även med klockslaget. Använd citattecken runt värdet i skriptet.

För ett permanent datum väljer du **Välj datum**, klickar på en dag och väljer **Infoga fast datum**. Omkörning av fel eller avvikelser använder samma datum som den ursprungliga körningen.

## Välj rätt servrar

![Serverlistan · Arbetsbok · Cell · Kör mot · Tilldela servrar… · Kör på 1 server](images/targets-sv.png)

### Tillfälligt eller sparat urval
1. För en enstaka körning, markera servrar i sidopanelen. Under **Kör mot** kan du klicka bort en server. Kontrollera alltid den slutliga listan i bekräftelsen.
2. För en återkommande körning, välj **Tilldela servrar…** i arbetsboken eller snabbåtgärden. Välj servrar eller mappar och spara. En mapp kan innehålla fler servrar nästa gång.
3. Högerklicka på en cell för att ge den egna mål. En cell använder i första hand sin egen tilldelning, därefter arbetsbokens och sist valet i sidopanelen. Använd **Kopiera servrar** och **Klistra in servrar** för samma tilldelning på flera celler.

### Varför saknas en server?

En värdregel som börjar med `#@` filtrerar urvalet. En snabbåtgärd med värdregel utan egen tilldelning kan matcha alla profiler. Kontrollera även att varje hoppserver finns. En ogiltig väg kan göra att servern hoppas över.

## Förväntningar och tester

![Förväntat resultat · Måste finnas · Får inte finnas · Testa mot senaste utskrift · Avvikelse · Spara](images/checks-sv.png)

### Fånga fel även vid slutkod noll
1. Kör en cell och läs utskriften. Högerklicka på cellen och välj **Förväntat resultat…**. Ange en text per rad som måste finnas eller inte får förekomma.
2. Om en kontroll ska svara `READY`, ange det som obligatorisk text. För mönstermatchning kan du använda ett reguljärt uttryck mellan snedstreck. Prova **Testa mot senaste utskrift** och spara.
3. Kör igen. Om skriptet lyckas men texten saknas visas **Avvikelse**. Läs vilken regel som utlöstes i utskriften.

### Bygg en testsvit

Högerklicka på en granskad arbetsbok och välj **Lägg till i testsviten**. En grön prick markerar medlemskap. **Kör alla tester** eller **Ctrl+Skift+R** tar med hela sviten oavsett kategorifilter. Välj **Ta ur testsviten** för att utesluta en bok.

## Bygg en snabbåtgärd

![Snabbåtgärder · Lägg till · Etikett · Variabel · Förhandsgranska · Spara](images/action-sv.png)

### Skapa ett formulär som skriver ut en hälsning
1. Välj **Snabbåtgärder → +**. Skriv namnet **Hälsning**. Klicka på **Lägg till** under fälten.
2. Skriv **Namn** som etikett, `name` som variabel och välj typen **Text**. Behåll **Obligatoriskt** och spara fältet. Etiketten syns i formuläret. Variabeln används av skriptet.
3. Skriv `printf 'Hej %s\n' "$name"` i skriptrutan. **Infoga variabel** placerar det valda fältets variabel vid markören. Välj **Förhandsgranska** för att se formuläret utan att ansluta.
4. Välj **Läsning**, spara och öppna åtgärden. Ange `Demo`, välj en testserver och klicka på **Kör åtgärd**. Bekräfta. Under Resultat ska du se **Hej Demo**.

### Återanvänd en mall

Högerklicka på en åtgärd och välj **Exportera…**. Använd filikonen **Importera snabbåtgärder** för att läsa en JSON-mall. Serverval följer inte med vid denna export. Läs skriptet och kontrollera eventuella värdregler.

## Fälttyper och val

![Inmatningsfält · Etikett · Variabel · Typ · Alternativ · Spara](images/fields-sv.png)

### Välj rätt kontroll
1. Öppna **Redigera… → Lägg till**. Variabelnamn får innehålla bokstäverna A–Z och a–z, siffror och understreck. Börja med bokstav eller understreck. Ge varje fält ett unikt namn.
2. Välj **Text** för en rad, **Flerradig text** för flera rader, **E-post** för adresskontroll eller **Nummer** för ett tal. Använd punkt för decimaler. **Lösenord** maskerar innehållet.
3. Välj **Datum** eller **Datum och tid**. Klicka på **Välj datum**, dubbelklicka i fältet eller tryck **Alt+↓**. Ange eventuell tid som `14:30:00` och välj en dag. Enbart datum i ett datum- och tidsfält får tiden midnatt.
4. **Rullista** ger ett val. **Flerval** ger flera. Ange alternativen med kommatecken, exempelvis `blue,green`. Skriptet får en kommaseparerad lista vid flerval. En **Kryssruta** ger `1` eller `0`.

Fält av typen **Automatisk** får också en kalender när namnet eller etiketten anger datum, till exempel **Datum för avaktivering** eller **Slutdatum**. Välj **Text** om du vill dölja kalendern.

### Manuellt läge

Välj **Manuellt** för att redigera en rad per fält. Exempel är `color:dropdown(blue,green) = Färg` och `notes:textarea? = Kommentar`. Frågetecken gör fältet valfritt. Återgå med **Visuellt**. Markera en rad och använd pilarna för ordningen.

## Generera lösenord

![Lösenordslängd · Teckentyper · Regler · Lösenord · Generera lösenord · Spara](images/password-sv.png)

### Fyll ett lösenordsfält
1. Ange typen **Lösenord** i snabbåtgärdens redigerare eller skriv `code:password = Lösenord` i manuellt läge. **Automatisk** känner även igen vanliga namn som `newPassword`.
2. Spara och öppna åtgärden. Klicka på **nyckeln** till höger om fältet för ett nytt värde. Bara det fältet ändras. Ögat visar eller döljer värdet. Klicka på nyckeln igen för att ersätta det.

### Anpassa generatorn

Öppna **Inställningar → Lösenord**. Skriv en längd mellan 8 och 128 eller använd plus och minus. Välj teckentyper och regler och klicka på **Spara**. Inställningen används nästa gång du genererar ett värde.

> Om du utesluter dubbletter måste det finnas tillräckligt många olika tecken. Välj fler teckentyper eller korta längden. Generatorn fyller formuläret. Serverns konto ändras först när ett skript utför ändringen.

## Granska och bekräfta

![Klassificering · Läsning · Ändring · Destruktiv · Avbryt · Kör på 1 server](images/review-sv.png)

### Ange vad skriptet gör

Välj **Klassificering** i redigeraren för en arbetsbok eller snabbåtgärd. **Läsning** hämtar information, **Ändring** ändrar tillstånd och **Destruktiv** kan ta bort data permanent. Äldre objekt kan vara **Oklassificerad**. Klassificeringen anges manuellt och begränsar inte kommandona.

### Kontrollera före körning
1. Läs skriptet, välj mål och tryck på körknappen. Läs klassificering och värden i bekräftelsen. Lösenordsfält visas maskerade. Kontrollera också vilka servrar som hoppas över.
2. Klicka på en server för att välja bort den. Kontrollera antalet servrar på knappen. Flera celler kan ge flera körningar på en enda server.
3. Destruktiva körningar kräver en extra markering. Om något är fel väljer du **Avbryt**. Annars bekräftar du och följer förloppet i **Resultat**.

> Stoppknappen stoppar kön efter pågående cell eller server. Redan utförda ändringar ligger kvar. Kontrollera resultatet innan du försöker igen.

## Resultat och historik

![Servrar · Godkända · Avvikelser · Fel · Bara avvikelser och fel · Exportera…](images/results-sv.png)

### Hitta vad som gick fel
1. Välj **Resultat**. Överst visas unika servrar och antal godkända kontroller, avvikelser och fel. Två kontroller på samma server räknas som två resultat men en server.
2. Klicka på en status för att filtrera. Klicka igen för alla rader. **Bara avvikelser och fel** döljer godkända kontroller i tabellen och utskriften.
3. Klicka på en rad för att hoppa till rätt utskrift. Läs slutkod och feltext. Klicka på en utskriftsrubrik för att fälla ihop avsnittet. Dubbelklicka på en resultatrad för att öppna serverns terminal.

### Kör om fel eller avvikelser

Välj **Kör om fel** eller **Kör om avvikelser** efter en körning. Bara de berörda kontrollerna på respektive server ingår. Granska målen och bekräfta igen. Ändringar kan upprepas. Snabbåtgärder använder formulärets aktuella värden. Omkörning gäller den senaste körningen tills du öppnar historiken eller stänger appen.

### Gå tillbaka och dela

Välj en tidigare körning i listan ovanför tabellen. De 30 senaste sparas. Stora utskrifter kan vara avkortade. **Exportera…** sparar CSV eller text. Exporten omfattar även filtrerade rader. Granska innehållet innan du delar det.

### Läs tabeller och kopiera text

Om appen känner igen en tabell i utskriften kan du växla mellan **Tabell** och **Råutskrift**. Dra i gränsen mellan resultatlistan och utskriften för mer plats. Markera text i råutskriften och högerklicka för att kopiera bara markeringen.

## Inställningar och flytt

![Allmänt · Terminal · Lösenord · Anslutningar · Data och historik · Spara](images/settings-sv.png)

### Anpassa appen
1. Klicka på kugghjulet längst ned till vänster. Under **Allmänt** väljer du språk och **Flik vid start**. Klicka på **Spara** och starta om appen. Guiden byter också språk.
2. Under **Terminal** granskar du utseendet före sparning. Ändringar gäller även öppna terminaler. **Lösenord** styr generatorn. **Anslutningar** hanterar WinSCP och hållna anslutningar.

### Flytta till en annan dator
1. Öppna **Data och historik → Exportera installation…**. Kryssa för de grupper du vill flytta, exempelvis arbetsböcker. Exporten omfattar alla objekt i de valda grupperna. Förvara filen privat eftersom den innehåller profiler och skript.
2. På den andra datorn väljer du **Importera installation…**. Vid namnkonflikter väljer du **Behåll det som finns här** eller **Ersätt med det från filen**. Kontrollera klassificeringar och tilldelningar efter importen. Ange sparade SSH-lösenord på nytt och kontrollera sökvägar till nyckelfiler.
3. **Öppna datamappen** visar lokala appfiler. **Rensa körhistoriken…** tar bort sparade körningar efter bekräftelse. Redan exporterade filer finns kvar.

## Felsökning

![Anslutningstest · Hoppserver · Målserver · Inloggning · Redigera… · Testa anslutning](images/trouble-sv.png)

### Jag kan inte ansluta
1. Öppna **Redigera… → Testa anslutning**. Vid timeout kontrollerar du nätverk, eventuell VPN, adress och port. Vid fel på ett hopp börjar du med den profil som testet anger.
2. Vid nekad inloggning kontrollerar du användarnamn, nyckelfil och sparat lösenord. Vid ändrad värdnyckel avbryter du och kontrollerar fingeravtrycket med administratören innan du fortsätter.

### Ett objekt saknas eller går inte att köra

Rensa flikens sökning med **Esc** och välj **Alla kategorier**. Kontrollera **Kör mot**, fasta tilldelningar, värdregler och att obligatoriska fält är ifyllda. Kontrollera att arbetsboksfilen finns kvar om den har flyttats.

### En filöverföring misslyckades

Välj **Uppdatera** eller **Anslut igen**. Kontrollera läs- och skrivrättigheter, ledigt utrymme och namnkonflikter. Om två namn bara skiljer sig i stora och små bokstäver, hämta dem separat under olika lokala namn.

## Kortkommandon

![Sök i fliken · Kommandopalett · Öppna terminal · Redigera · Kör · Hjälp](images/keys-sv.png)

### I huvudfönstret

**F1** öppnar hjälpen. **Ctrl+K** söker i fliken. **Ctrl+Skift+P** söker i kommandopaletten. **Ctrl+T** öppnar terminalen för en markerad server.

**Ctrl+E** redigerar det markerade objektet. **Ctrl+R** kör den öppna boken, cellen med fokus eller snabbåtgärden. **Ctrl+Skift+R** kör testsviten. Läs alltid bekräftelsen.

### I terminalen

**Ctrl+Skift+C** kopierar och **Ctrl+Skift+V** klistrar in. **Skift+högerklick** öppnar menyn. De flesta övriga tangenter skickas till servern.

### I fillistan

**Ctrl+A** markerar alla synliga filer. **Esc** avmarkerar. **Enter** öppnar en mapp. **Delete** frågar om en enskild fil ska raderas.
