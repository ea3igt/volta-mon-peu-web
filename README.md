# La volta al món a peu · web de dades

Pàgina responsive que transforma els tracks GPX públics d’Enric Luzan en un mapa i un conjunt d’estadístiques actualitzables.

## Què conserva

- distància acumulada, dies efectius, mitjanes, tracks i territoris;
- territori del track més recent, que actualitza automàticament el títol de l'estat del viatge;
- mapa complet, inici i final, extrems N/S/E/O i temperatura màxima;
- evolució acumulada, volum mensual i distància, velocitat mitjana i desnivell per territori;
- evolució de l'eficiència aeròbica relativa, comparant la resposta cardíaca davant esforços estimats equivalents;
- etapa més llarga, ratxes, pausa, desnivell total i diari, altitud i relació ruta/línia recta;
- velocitat màxima calculada en una finestra sostinguda de cinc minuts;
- extrems de freqüència cardíaca, temperatura màxima i densitat del rastre digital.

## Actualització manual

Des de l’arrel del projecte:

```powershell
python scripts/update_data.py
```

L’script descarrega la branca `main` del repositori públic `Ercoman2/GPX-LVM`, recalcula totes les magnituds, renova el catàleg públic de capítols de YouTube i actualitza `data/stats.json`. Els topònims es desen a `data/geocode-cache.json` per evitar consultes repetides.

Per treballar amb una còpia local dels GPX:

```powershell
python scripts/update_data.py --source "C:\ruta\a\GPX-LVM-main" --no-geocode
```

## Visualització local

Com que el web carrega un fitxer JSON, cal obrir-lo amb un servidor local:

```powershell
python -m http.server 8080
```

Després, obre `http://localhost:8080`.

En restaurar una pestanya, el web força una recàrrega amb una URL temporal sense memòria cau si Chrome la recupera des de la memòria de navegació o si les dades no s'han carregat al cap de deu segons. La protecció només ho intenta una vegada cada trenta segons per evitar bucles, i elimina el paràmetre temporal quan la càrrega acaba correctament.

## Fites de cada 1.000 km

Al final de «Temps i distància», la taula «Cada 1.000 quilòmetres» mostra totes les fites assolides: quilòmetre, data i hora local amb desplaçament UTC, dia natural del viatge (30/11/2025 = dia 1), coordenades enllaçades a OpenStreetMap i referència geogràfica propera. El número de la columna «Dia del viatge» enllaça directament al capítol corresponent de YouTube quan hi ha una coincidència única verificada; conserva el format numèric compacte de la taula.

El càlcul segueix l’ordre cronològic dels tracks i les distàncies de `routes.csv`, igual que el total de la web. Reprodueix el còmput tridimensional de la font (`gpxpy.length_3d`, amb altitud i radi WGS84); s’ha comprovat que coincideix amb el manifest a les vuit etapes de les fites inicials. Dins de cada track, normalitza la longitud contínua a la distància del manifest si cal i interpola coordenades i hora entre els dos punts que envolten la fita. No uneix segments GPX separats ni inventa hores si falten marques temporals. La posició i l’hora són estimacions, no mesures exactes. La columna «Lloc» mostra només localitat, regió i país, separats per punts volats, sense carrers, codis postals ni subdivisions addicionals. Nominatim consulta l’adreça estructurada i conserva aquesta etiqueta breu amb claus `milestone-place:` a `data/geocode-cache.json`; una consulta fallida es torna a intentar en actualitzacions posteriors. Les fites noves s’incorporen automàticament en cada recàlcul.

Proves del càlcul: `python scripts/test_distance_milestones.py`.

## Dies de viatge i capítols de YouTube

Els extrems geogràfics, els episodis de temperatura màxima i els extrems cardíacs mostren la data i **«Dia XX del viatge»**, amb el 30/11/2025 com a dia 1, també durant descansos. Aquest mateix text enllaça al capítol corresponent d’[Enric Adventures](https://www.youtube.com/@EnricAdventures), en una pestanya nova, quan hi ha una única coincidència verificada pel número de dia del títol. No s’hi afegeix un botó ni un text separat de «Veure capítol».

A «Una ruta fora d’escala» s’aplica el mateix criteri a les quatre fites amb un dia concret: etapa més llarga, velocitat màxima, altitud màxima i dia amb més desnivell positiu. Les ratxes, pauses, mitjanes i totals continuen referits als seus períodes i no s’atribueixen a un únic dia ni capítol.

Les tres seccions reutilitzen `journeyDayElement` d’`assets/app.js`. En carregar les dades, tant el text del dia com l’enllaç es calculen de nou a partir de la **data vigent del registre** i del **catàleg vigent de capítols**, sense fixar URLs dins de cada rècord. Un canvi de data actualitza el dia i el vídeo; una coincidència nova permet afegir l’enllaç, i una coincidència absent o ambigua deixa el dia com a text. El còmput utilitza dates de calendari en UTC per evitar desviacions pel canvi d’hora. A la taula de quilòmetres també es deriva el dia de la data, perquè un `journey_day` antic no pugui descoordinar el número i l’enllaç.

`scripts/youtube_chapters.py` consulta el catàleg públic de la pestanya de vídeos del canal `UCDawX1bxeC4-hZiGnkqevbw`, sense credencials, reproducció de vídeos ni clau d’API. Reconeix títols de «La Volta al Món a Peu», inclosos diversos dies en un mateix capítol. No utilitza la data de publicació per assignar-los. El catàleg queda a `youtube` dins de `data/stats.json` i es refresca durant els recàlculs habituals, també en els dos reforços diaris encara que no hi hagi tracks nous. Un número absent o ambigu es mostra sense enllaç.

La primera consulta recupera l’històric fins al dia 1; les següents incorporen vídeos recents fins a retrobar el catàleg conegut. Les lectures tenen límit de mida (8 MiB), temps i paginació (20 pàgines). Si YouTube falla o canvia el seu format públic, es conserva l’índex ja verificat i la resta de la web continua actualitzant-se. Només es desen identificadors, títols públics i dies; mai identificadors de visitant ni tokens de pàgina. `--no-youtube` conserva el catàleg existent per treballar sense xarxa.

Les 12 proves de correspondència s’executen amb `python scripts/test_youtube_chapters.py`. Les cinc proves de `node scripts/test_journey_links.mjs` comproven el dia inicial i els canvis d’hora, la renovació del dia i el vídeo quan canvia una data, l’aparició posterior d’un capítol i la substitució o ambigüitat dels vídeos. Ambdues suites s’executen a GitHub Actions, juntament amb les proves del planificador.

## Analítica de visites

El web utilitza **Cloudflare Web Analytics**, mitjançant el fragment oficial inclòs al final d’`index.html`. El servei comença a comptar visites i pàgines vistes des de l’activació; no recupera dades anteriors i no identifica visitants individuals.

La propietat està configurada per a `ea3igt.github.io`. Si aquest domini allotja altres projectes, al tauler de Cloudflare cal filtrar el camí `/volta-mon-peu-web/` per consultar només aquest web.

## Eficiència aeròbica relativa

La secció **«Evolució de l’eficiència aeròbica»** utilitza finestres contínues de cinc minuts amb temps, altitud, cadència i freqüència cardíaca vàlids. Només admet velocitats mitjanes de 2,5 a 7,0 km/h i descarta aturades, salts GPS, lectures cardíaques fora de rang i finestres incompletes.

La demanda física s'estima en W/kg a partir de la velocitat i del pendent, aplicant la funció de cost metabòlic de la marxa de [Minetti et al. (2002)](https://doi.org/10.1152/japplphysiol.01177.2001). Un model calculat sobre tot el registre ajusta la freqüència cardíaca segons aquesta demanda, l'altitud i el moment de l'etapa. El resultat es resumeix amb una mediana mòbil de 28 dies i es normalitza a **100** durant el període de referència de l'1 al 28 de desembre de 2025. Un valor superior a 100 indica que la freqüència cardíaca ajustada és inferior a la del període inicial davant una demanda estimada comparable.

El gràfic marca automàticament cada canvi de territori amb una línia vertical i situa el nom corresponent en diagonal a la part superior. Quan dos canvis són molt pròxims, obre les etiquetes cap a costats oposats amb connectors diagonals puntejats que prolonguen les línies verticals; si encara no hi ha prou espai, conserva la línia i omet l'etiqueta per evitar solapaments.

El color del gràfic segueix el calendari del viatge: es manté verd per defecte i només destaca en carbassa pàl·lid els períodes de descans consecutius de més de tres dies sense tracks. La llegenda diferencia explícitament tots dos estats.

És un indicador exploratori i longitudinal, no una mesura clínica ni una estimació directa de VO₂max, calories, diagnòstic mèdic o estat de salut. La calor, la hidratació, la fatiga, el terreny, el pes transportat, l'aclimatació i possibles canvis de sensor poden influir en el resultat. La temperatura del dispositiu no s'utilitza com a temperatura ambiental.

## Comprovació periòdica i publicació

La planificació principal s'executa amb el Cloudflare Worker `volta-mon-peu-scheduler`. El seu Cron Trigger és `5-59/10 * * * *`: comprova si el manifest `routes.csv` de la font ha canviat als minuts **05, 15, 25, 35, 45 i 55** de cada hora. Per fer-ho, calcula el seu SHA-256 i en compara els primers 16 caràcters amb `data/source-fingerprint.txt` publicat. Aquest fitxer de 17 bytes es genera amb `meta.source_fingerprint` en cada recàlcul i es publica juntament amb `data/stats.json`. Quan són diferents demana a l'API de GitHub que iniciï `.github/workflows/actualitza-i-publica.yml` sobre la branca `main` mitjançant `workflow_dispatch`, indicant `origen=cloudflare`.

Si el manifest no ha canviat, el Worker consulta el feed públic d'Enric Adventures i compara els identificadors dels vídeos recents amb `data/youtube-video-ids.txt`, un índex compacte generat a partir del catàleg verificat en cada actualització. Si hi ha un vídeo desconegut, inicia el mateix workflow amb `origen=cloudflare-youtube`: `scripts/update_data.py --youtube-only` renova només el catàleg, sense descarregar els GPX ni recalcular les estadístiques. Si falla el feed o l'índex, fa aquesta comprovació lleugera als minuts 15 i 45, i manté independent la detecció dels GPX. Es limita el feed a 128 KiB i l'índex a 64 KiB. La consulta del canal de YouTube conserva els vídeos verificats si hi ha errors i incorpora també els identificadors i títols del feed públic si està disponible. No es modifica el cron ni el token.

El codi canònic del Worker es conserva a `cloudflare/worker.js`. El Worker no necessita emmagatzematge propi: el fingerprint anterior queda persistent al repositori i a GitHub Pages dins de `data/source-fingerprint.txt`. Les consultes es fan sense memòria cau, amb deu segons de temps límit. El Worker mai descarrega ni interpreta el JSON complet d'estadístiques: així el seu cost queda acotat encara que creixi el viatge. Limita la lectura del manifest a 128 KiB i la del fingerprint a 128 bytes; si se superen aquests límits o falla la comparació, inicia GitHub Actions directament. Aquest criteri evita que el creixement de les dades torni a causar l'error `exceededCpu` detectat el 25/10/2026.

El Worker utilitza el secret xifrat `GITHUB_TOKEN`, que conté un token de GitHub d'accés detallat, restringit al repositori `ea3igt/volta-mon-peu-web` i amb permís d'escriptura per a GitHub Actions. El secret ha de formar part de la versió activa del Worker, amb el 100% del trànsit. El token no es desa mai al repositori.

Com a reforç, GitHub Actions conserva dues actualitzacions programades a les **00:37 i 12:37, hora de Catalunya**, vint minuts després de la planificació principal de Cloudflare. GitHub interpreta els cron en UTC i no permet indicar-hi directament `Europe/Madrid`; per respectar automàticament l'horari d'estiu i el d'hivern, el workflow declara quatre hores UTC candidates i el job `valida_horari` només autoritza les dues que corresponen al desplaçament vigent (`+0200` o `+0100`). Les altres dues execucions candidates queden omeses abans de descarregar o publicar res.

Quan Cloudflare detecta un canvi de GPX, i també en les dues execucions de reforç, GitHub Actions fa aquest procés:

1. descarregar els GPX, recalcular les dades i renovar el catàleg de YouTube;
2. desar els canvis al repositori quan hi hagi dades noves o canvis en el catàleg de capítols;
3. comparar el contingut complet de `data/stats.json` i l'índex `data/youtube-video-ids.txt` del repositori amb els que serveix realment GitHub Pages (no només el fingerprint GPX);
4. publicar el web si les dades han canviat o si la versió pública ha quedat endarrerida.

`scripts/update_data.py` conserva `meta.updated_at` quan totes les dades calculades són idèntiques; per tant, una comprovació sense novetats no modifica artificialment `data/stats.json`. Els reforços de les 00:37 i les 12:37 sempre recalculen la font completa, de manera que també poden detectar correccions d'un GPX encara que `routes.csv` no hagi canviat. Si el repositori i el web públic ja coincideixen, ometen el commit i el desplegament.

La segona comprovació evita un punt feble: si GitHub aconsegueix desar dades noves dels GPX al repositori però falla durant el desplegament de Pages, la següent execució detecta que el contingut públic encara és antic i torna a publicar encara que el recàlcul ja no generi cap canvi. Si no es pot descarregar o interpretar el `stats.json` públic, el workflow aplica un criteri segur i també intenta publicar. El fingerprint identifica el manifest GPX, no tot el catàleg de YouTube ni el codi. Per això, una actualització exclusiva de YouTube es verifica també comparant íntegrament les dades publicades. Una execució manual continua permetent forçar-ne la publicació.

Els `push` a `main` continuen activant el procés, però només forcen una publicació si modifiquen fitxers visibles (`index.html`, `assets/` o `data/`), si el recàlcul canvia les dades o si el web públic està endarrerit. Per tant, canvis exclusivament documentals o tècnics —com `README.md`, `cloudflare/`, `scripts/` o `.github/`— no generen un desplegament innecessari quan les dades ja estan sincronitzades. L'execució manual des de GitHub Actions sí que continua forçant la publicació. A Cloudflare, una comprovació sense novetats apareix a **Observability** amb el missatge `No hi ha dades noves; no s'inicia GitHub.`; quan detecta un canvi, apareix `Workflow de GitHub iniciat correctament.` i a GitHub es crea una execució `workflow_dispatch`.

Quan caduqui el token de GitHub, cal crear-ne un de nou amb els mateixos límits i permisos, substituir el valor de `GITHUB_TOKEN` a **Cloudflare → Workers & Pages → volta-mon-peu-scheduler → Settings → Variables and Secrets** i desplegar la versió nova perquè quedi activa.

### Manteniment coordinat del recordatori

El calendari principal conté l'esdeveniment **«Renovar i validar el token de GitHub de La volta al món a peu»**, programat inicialment per al **23 d'agost de 2027 a les 09:00**, una setmana abans de la caducitat prevista del token. Les seves instruccions formen part de la documentació operativa del projecte.

Abans de donar per tancat qualsevol canvi que afecti el Worker, el Cron Trigger, `GITHUB_TOKEN`, el workflow de GitHub Actions, la detecció de noves dades o la publicació de Pages, cal revisar també aquest esdeveniment i actualitzar-lo si el procediment de renovació o verificació ha canviat. Quan es renovi el token, s'hi ha d'anotar la caducitat nova i traslladar el recordatori a una setmana abans. Això evita que el calendari conservi instruccions obsoletes encara que el codi i aquest README estiguin actualitzats.

### Comprovació obligatòria després de canvis a Cloudflare

Cloudflare separa les **versions desades** del **desplegament actiu**. Modificar el codi, afegir un secret o canviar un binding pot crear una versió nova sense assignar-li automàticament el trànsit del Worker. Que una versió aparegui com a `Latest` o a `Version History` no garanteix que sigui la que atén les peticions o els Cron Triggers.

Després de qualsevol canvi de codi, secret o binding:

1. obrir **Deployments**;
2. comprovar que la versió que conté el canvi aparegui a **Active deployment**;
3. comprovar que tingui el **100% del trànsit**;
4. si només figura a **Version History**, obrir el menú `···`, seleccionar **Deploy version** o **Promote** i assignar-li el 100%;
5. verificar a **Observability** una execució sense errors i, en aquest projecte, confirmar a GitHub Actions que s'ha creat una execució `workflow_dispatch`.

Un canvi exclusiu del Cron Trigger no crea necessàriament una versió de codi i no requereix `Deploy version`; cal desar-lo a **Settings → Trigger events**, recarregar la pàgina per confirmar l'horari i deixar fins a 15 minuts perquè es propagui. En canvi, qualsevol canvi de codi, secrets o bindings exigeix comprovar explícitament la versió activa.

Per activar-ho, crea un repositori de GitHub amb aquests fitxers i, a **Settings → Pages → Build and deployment**, selecciona **GitHub Actions**.

## Fonts i criteris

- Dades de ruta: [Ercoman2/GPX-LVM](https://github.com/Ercoman2/GPX-LVM).
- El mapa separa el traçat enregistrat en segments i uneix amb una línia vermella puntejada els salts superiors a 50 metres entre tracks consecutius o entre segments GPX diferenciats. La distància normal entre punts d’un mateix segment no es considera un buit de track.
- El mapa és interactiu: permet zoom amb la roda, gest de pinça, controls o teclat, i desplaçament per arrossegament. A partir de 2× substitueix la ruta general per una geometria detallada mostrejada aproximadament cada 200 metres.
- Els països recorreguts es destaquen amb un gris més fosc. La detecció es fa automàticament comprovant en quin polígon geogràfic cau el punt representatiu de cada territori, de manera que també s'aplica als països nous que s'incorporin a la ruta.
- Els noms dels territoris recorreguts i de les ciutats principals es distribueixen dinàmicament segons l’espai disponible. Les ciutats provenen de Natural Earth (població mínima de 50.000 habitants o capitals) i només s’incorporen si el track passa a menys de 15 km; en ampliar el mapa n’apareixen progressivament més.
- Topònims: geocodificació inversa d’OpenStreetMap Nominatim, amb memòria cau local.
- Ciutats del mapa: [Natural Earth · Populated Places](https://www.naturalearthdata.com/downloads/10m-cultural-vectors/10m-populated-places/), referència local actualitzable amb `python scripts/update_city_reference.py`.
- La temperatura màxima és la lectura del dispositiu; no s’interpreta com a temperatura ambiental.
- Catalunya es manté sempre com un territori estadístic independent d’Espanya; els trams de Catalunya i de la resta d’Espanya no s’agrupen.
- El títol de l'estat del viatge es genera a partir del territori del track més recent. Per als territoris coneguts mostra una forma catalana natural, com «Ara, al Tadjikistan»; si apareix un territori nou sense forma configurada, utilitza «Ubicació actual: …» perquè el contingut continuï actualitzant-se sense intervenció manual.
- Les etapes per territori són els dies diferents amb almenys un track; els dies naturals són el període inclusiu entre el primer i l’últim dia amb track al territori, excepte quan es coneix la data real d’un canvi de territori sense GPX. El vol del Pakistan a l’Índia del 14/11/2026 assigna aquest dia a l’Índia (i el 13/11 al Pakistan), sense afegir quilòmetres ni etapes. La data del canvi també s’aplica al gràfic d’eficiència aeròbica.
- La distància mitjana per etapa de cada territori divideix els quilòmetres totals pel nombre de dies diferents amb almenys un track.
- La velocitat mitjana de cada territori divideix la distància GPS dels intervals vàlids en moviment pel temps dels mateixos intervals. Si hi ha cadència útil, es fa servir per detectar el moviment; quan no n’hi ha, es detecta pel GPS (velocitat mínima estimada d’1 km/h). Es descarten intervals de més de 60 segons, canvis de segment i velocitats instantànies superiors a 12 km/h. La distància total i les etapes continuen provenint del manifest.
- La velocitat màxima rebutja salts GPS i exigeix una finestra contínua d’almenys cinc minuts amb cadència registrada.
- L'índex d'eficiència aeròbica és relatiu al mateix viatger: combina finestres de cinc minuts, demanda metabòlica estimada per velocitat i pendent, ajust per altitud i moment de l'etapa, i una mediana mòbil de 28 dies. No s'ha d'interpretar com una prova de laboratori.
- El desnivell positiu es calcula sobre un perfil reomplert cada 10 metres. Només se sumen pujades confirmades d’almenys 3 metres, que es tanquen quan el perfil baixa 3 metres des del cim local; així s’eviten les petites oscil·lacions del GPS sense perdre els ascensos reals.

## Continuïtat entre xats

Per reprendre el projecte, llegir íntegrament aquest README i el document vigent indicat a `CarryOn/README.md` dins de la carpeta local. El README conserva els criteris estables i el Carry-On recull l’estat verificat, les decisions validades, les versions publicades i les tasques pendents. Els Carry-On anteriors són històrics i es preserven; `CarryOn/` queda fora dels commits llevat de petició expressa. Abans de modificar res, revisar els fitxers actuals i sincronitzar les dades automàtiques amb `git pull --ff-only origin main`.
