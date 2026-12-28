# [🔗][aco-ejor] *Ant colony optimization for path planning in search and rescue operations*

ACO algorithm variants where the goal is to maximize the probability of finding a moving search object with Markovian motion, given finite time and resources (amount of scans). Search planning is usually quite complex because it is conducted under time pressure and scarcity of info/resources.

Optimal Search Path, OSP (1979), for a moving search object, is NP-hard. This algorithm was then adapted to OSPV, adding the concept of visibility (regions89’ju other than the searcher’s location may be visible from afar, adds realism); ACO has been applied too.  
\>\>\> Ant Search Path with Visibility (ASPV) algorithm.  
Search theory problems are differently formulated depending on the situation.

- Moving/active search object:  
  - double sided: moving depending on the searcher’s actions, cooperative or evading;  
  - one sided: object moves independently of the searcher’s actions. Depending on the searcher’s movement constraints:  
    - path-constrained moving target search: searcher has to follow a path,  
    - optimal search density problem, no path constraint.  
  - Location of the target may depend from initial position or solely from the current position (Markovian motion).  
  - Continuous search effort: continuous objective function, convex set of problem constraints.  
  - Discrete search effort is measured by the total number of deployed searchers over an area of interest  
  - Detection search: stops after the first detection (OSP is a single-sided detection search, solved by a graph that maximizes the probability of finding the object, NP-hard).  
- Stationary search object.

**Optimal search path with visibility (OSPV)**  
Visibility is a crucial assumption for achieving models that reflect the way searching is actually conducted.   
OSPV is a single-sided detection search for an object moving in a discrete environment of N regions according to a Markovian model. Want to construct a search plan maximizing the probability of finding the object under the given visibility and accessibility constraints. A unit of search effort is defined as a scan by the searcher from its location to a visible region, while a search may consist of a team of agents following a common path while scanning one or many different region simultaneously.  
![][image1]

- P search plan, consisting of a set Y of positions and a set E of efforts.  
- A position at time t is accessible by the position at time t-1;  
- if the effort allocation at time t for a region r is positive, then r is visible from position t;  
- the effort allocation at time 0 is null.

The search P is considered feasible iff it respects all 5 equations; and it will be called optimal iff it maximizes the cumulative overall probability of success (COS).

- *Presence* C(r,t) when the obj is located in r at time t.  
- *Motion* M(s,r,t) when the obj moves from a region r to a region s at time t.  
- *Detection* D(s,r,t,q) when  an allocation of q scans from region s detects an obj located in r at time t (wlog, we assume that r and s coincide).  
  👁️: Being this a detection search, the search will stop as soon as a detection occurs.

Motion model: Movement of the object is described by a matrix M where M(s,r) is the probability of it moving from region s to region r  within a time step (stationary Markovian).  
Detection model: podt(s,r,q) is the conditional probability of a detection occurring at time t when a searcher in region s assigns q scans to region r This is conditional to the obj’s presence in region r. This quantity depends from the sensor’s characteristic; the detection law is commonly modelled as exponential.  
![][image2]  
Presence model: define a prior probability of the object being in region r before the search is initiated and then update it at every time step t, obtaining the joint prob of the obj arriving from region s and not being detected in region s before t.  
![][image3]  
Performance measures: define the local probability of success pos as the joint prob of a presence and a detection event. This is to be maximized across all regions and time steps. We will then be looking a the cumulative probability of success COS. If the search at time t-1 is unsuccessful, then the presence model will be updated accordingly.  
MILP (?)  
**Using ants for search path planning with visibility (ASPV)**  
At each iteration, each ant in the colony builds a single solution by selecting components according to the shared knowledge of components’ quality.  
\>\>\> In this case, the solution is made up of two components: a *destination* r at time t and an *effort allocation* to one or many regions at time t.  
One cycle/iteration: generation (one solution per ant) \+ update of the trails (following the pheromone model/update rule).  
Enhancement strategies:

- intensification: converging to better solutions, e.g. *pheromone boosting*.  
- Diversification: avoiding stagnation.  
- Restart: reinitializing when there is no local improvement.

Implementation of 96 different algorithm variants, playing on pheromone initialization \+ pheromone update \+ presence of restarts \+ presence of boosting.  
![][image4]

1. Pheromone initialization: can be uniform or random (sampled from a random \[0,1\] uniform distribution); normalized values for each table.  
   👁️: Problem-specific knowledge might help here: use OSPV-based pheromone initialization procedure to adjust level accordingly to region visibility.  
     
   Initialize a table for the pheromone on the move components and one for the pheromone on effort units allocation components. Optional normalization and/or boosting here.  
2. In each cycle:  
   1. construct a new candidate solution set C based on pheromone trails;  
   2. update the pheromone tables;  
   3. update the best-so-far solution Pbest;  
   4. optional restart here.  
3. Stop criterion based on a time limit.

Pheromone boosting: initializing pheromone values with prior knowledge, directing ants towards a promising subspace of the solution space.

Pheromone updates with restarts

Different approaches to lost person search:

- marine  
- drones  
- 

[Cheryn/sar\_swarm][sar-swarm]: investigation and simulation of search and rescue missions with Particle Swarm Optimisation (PSO) for target searching and Genetic Algorithm (GA) for shortest path planning  \+ inspyred ?  
Map creation in python:  
[Stack Overflow: how to make an interactive 2D grid in a window in Python][so-grid]  
what we need to do is turning a map into a grid, get the data form:  
**Fonti ufficiali del Trentino**

* **Dati aperti del Trentino (dati.trentino.it)** e il **Geocatalogo/SIAT della Provincia**: il catalogo contiene centinaia di dataset da molti enti diversi, con download di layer vettoriali e raster. Cerca “foreste”, “particelle forestali”, “uso del suolo”, “carta forestale”. [provincia](https://www.ufficiostampa.provincia.tn.it/content/view/pdf/7224)  
* **Servizio Foreste della PAT**: pubblica come open data le particelle forestali, scaricabili in formato zip tramite il geoportale provinciale (la scheda è sull’INSPIRE Geoportal europeo). [europa][inspire-tn]  
* **Unità di gestione forestale (FEM)**: esiste un GeoPackage con oltre 121.000 poligoni di unità di gestione forestale, derivati dal sistema provinciale di gestione forestale. Lo trovi su openpub.fmach.it. [fmach](https://openpub.fmach.it/handle/10449/95755)

**Altre fonti utili (le conosco ma non le ho verificate ora)**

* **Copernicus Land Monitoring**: Tree Cover Density e Forest Type, raster a 10 m per tutta Europa, già in forma di griglia.  
* **CORINE Land Cover**: classi di uso del suolo, compresi i vari tipi di bosco.  
* **TINITALY DEM** (INGV): modello digitale del terreno a 10 m, utile se vuoi pendenza e quota come costo del percorso.  
* **OpenStreetMap** (via Geofabrik o Overpass Turbo): boschi (`landuse=forest`, `natural=wood`), sentieri e strade forestali. [Nordest](https://download.geofabrik.de/europe/italy/nord-est.html) oppure [Alpi](https://download.geofabrik.de/europe/alps.html)




their PSO comes from [Medium: implementing PSO in Python][medium-pso]

ACO for path planning [OnePetro: A Review of Improved Methods for Ant Colony …][onepetro-aco]  
Resources:  
[github repos][gh-aco-search]

Issues:  
data ? Generate a huge graph and randomly put the objective somewhere? or do we mine graphs from maps 

In pratica costruisci una griglia (es. 30-100 m per cella) in cui ogni cella ha una **probabilità a priori** (da ISRID/LPB e distanza dall’ultimo punto noto), un **costo di attraversamento** (DEM \+ land cover) e una **probabilità di detection** (vegetazione). L’euristica η delle formiche diventa qualcosa come probabilità × detection / costo, mentre il feromone codifica la memoria dei percorsi buoni. Come baseline conviene confrontare con lawnmower, spirale e ricerca greedy. → solitamente dati sintetici

# [🔗][sarenv]**SAREnv: An Open-Source Dataset and Benchmark Tool for Informed Wilderness Search and Rescue Using UAVs**

includes 60 high-resolution geospatial scenarios, resulting from 15 representative *Regions of Interest (ROI)*, of distinct european environments and probabilistic lost person models derived from empirical data and an evaluation framework that provides path-planning algorithms, performance metrics, and custom SAR datasets (synthetic).

**Main Parameters:**

- terrain data: elevation, vegetation, trails  
- lost person demographics  
- contextual information  
- designated *Initial Planning Point (IPP)*

**Possible approaches:**

- Coverage Path Planning (CPP): ensure that the sensor passes over the whole defined area at least once → *lawnmower* pattern  
- decompose search area into subsections for parallel coverage  
- hierarchical teaming: different UAV on different altitudes   
- Probability of Containment (POC) map: likelihood that the lost person is in one point or another over the search area  
- Hybrid methods: area is partitioned into disjointed high-likelihood sub-regions based on the prior probability map. Each sub-region becomes a *Traveling Salesman Problem*.

Scenarios include a variety of climates (dry/humid) and topographies (flat/mountainous). Each data point includes a 30 x 30 m resolution probability map of prior probabilities of finding a lost person.

**Types of terrain:**

- feature-rich areas: high density of roads, trails, water, buildings, etc.  
- feature-homogeneous areas: single land cover/feature type (ex. large forest regions)  
- water-dominant areas

→ METADATA: environment type, climate zone, central region coordinates, probability map resolution, search radius, geospatial features relevant to SAR from OpenStreetMap (OSM) categorized according to *lost person behavior* framework. Each feature is represented in GeoJSON

**Feature extraction:**  
start from a discrete set of geospatial features, sourced from OSM, chosen by empirical findings from *lost person behavior*, which identifies correlations between locations and specific environmental characteristics.  
→ the dataset’s tools allow automatic querying and extraction of such features from OSM.  
Then, these linear OSM features are translated into searchable 2-dimensional spaces by addition of a buffer of the same size as the probability map’s grid.

**Probability map generation:**  
A normalized *probability of area (POA)* is computed for each feature from *feature type probability*, the prior probability that a person is found in a certain feature type based on historical data, and *spatial likelihood*, the likelihood of finding the lost person at a certain distance (Euclidean) from the *IPP*, both computed as weights.   
A logarithmic-normal probability distribution has been proven to better capture the data’s characteristics.   
Overall likelihood score is computed on the assumption the *feature type probability* and *spatial likelihood* are independent by multiplying the two. The resulting POA is the normalization of overall likelihood score.

**Lost person locations:**  
Synthetically modeled from established probability distributions. Feature type is sampled on the probability correlated with said feature, weighted on its POA; location is randomly sampled within that feature.  
Samples can be uniformly placed at random according to a user-definable percentage.

**Benchmark:**  
4 baseline algorithms:

- Concentric Circles: concentric paths are divided among units  
- Pizza Zigzag: circular search are is divided into “slices”, each assigned to a search unit and covered with a zigzag pattern  
- Greedy: prioritizes not revisiting cells, uses random exploration when all neighboring spaces are visited.  
- Random Exploration

The first two are categorized as *Exhaustive planners*, the other two as *non-exhaustive, exploratory planners*, as they do not guarantee complete coverage

3 performance metrics:

1. Accumulated Probability of Detection: computed as the integral of the prior probability over the portions of the environment visible from the path. Search path are biased towards areas of high probability (informed coverage strategies).  
2. Time-discounted Probability of Detection: an exponential discounting function ${{\lambda }^{}}^{t(x)}$, with $\lambda \in \ (0,\ 1)$ and t(x) as the time discount, is added to the previous case to incentivize early discovery of high-likelihood regions and better represent the fact that the lost person’s location accuracy decays with time. Optimizes efficiency under resource constraints.   
3. Lost Person Discovery Score: number of synthetic lost people discovered during a path.

→ results are fully reproducible by any dataset and require minimal code

CONS:

- it’s a simulation: may differ from real-world  
- statistical independence assumption between *feature type probabilities* and *spatial probabilities*: might not be true in some cases  
- trade-off input data quality \<-\> computational cost → needs high fidelity probability maps to work properly  
- computationally expensive overall → scalability

PROS:

- standardized  
- repeatable  
- diverse  
- modular  
- custom probability models application  
- version control

→ exploratory methods seem to work best in time-critical scenarios (metric 2.)

→ look into WiSARD, thermal and image-based wilderness SAR dataset  
→ GitHub repo: [https\://github.com/namurproject/SAREnv](https://github.com/namurproject/SAREnv) 

[🔗][byu-uav] **UAV Intelligent Path Planning for Wilderness Search and Rescue:**  
creates a probability distribution map for finding the missing person based upon terrain features, profile of the missing person, weather conditions, and subjective judgment of expert searchers.   
Input: starting point, optional ending point, specified flying time  
Output: **path that covers as much of the probability distribution as possible**

Based upon the standard Orienteering Problem (OP) and coverage problem.

**Problem formulation and parameters:**  
discretized combinatorial optimization problem w.r.t. probability accumulated in the 2D space. The UAV cameras are supposed to have a 100% target detection rate by one glimpse.

- effective search radius increases by approximately 3km/hour.  
- 60x60 probability grid with 24x24 nodes   
- total area 2.0736 km^2  
- full coverage time by UAV: 2 hours (can only move in 4 directions, 90° turns)  
- UAV takes 2 second to go from one node to the next (close to real-time measures)

Each path can be represented as a sequence of probability nodes. The number of unique nodes visited is less than or equal to the length of the path.The optimal path (to be approximated) produces the maximum cumulative probabilities within reasonable computation time.  
Uses Complete-coverage algorithm, Local Hill Climbing algorithm, Genetic Algorithms developed by the authors.  
Results are experimental, achieved through a simulation.

\*seems very different from the approach we want to pursue so I’ll stop the notes here, since it seems like a waste of time to me. Anyways, if there’s a need to get more info from here, I got it on my tablet\*

# [An agent-based model reveals lost person behavior based on data from wilderness search and rescue \| Scientific Reports][hashimoto] uses a Monte Carlo agent model (no learning): a grid search over 462 strategy mixes, fit to 65 ISRID hikers with the energy distance

# 

# [🔗][bayes-lpb]**A Bayesian approach to modeling lost person behaviors based on terrain features in Wilderness Search and Rescue**

→ Wilderness Search and Rescue (WiSaR) operations have limited resources in most cases, as limited personnel is deployed and, as time passes, survivability of the lost person decreases, widening the search radius (about 3 km/hour) → high probabilities take priority 

A Bayesian model allows for inclusion of subjective prior data and uncertainty even after computation, making them easy to extend and update dynamically.

**TERRAIN FEATURES:**

- topography  
- vegetation density  
- local slope (terrain elevation)

1. Collect terrain information: discretize the topography, vegetation and elevation datasets for the area of interest → compute all possible states as 3-tuples *(topography, vegetation, elevation)*  
2. Discretize the search area into a hexagonal tessellation (distance from the center of one cell to the one of its neighbors is always the same) → each cell is a *state*  
3. Compute elevation difference between neighboring cells and identify significant values → *if elevation difference \> threshold \= local slope*

4. TRANSITION MATRIX:  
   Collect human behavior data: obtain domain experts’ opinion on the probability the lost person would travel from one terrain feature to another. Probabilities are continuous and only refer to transition within the same category of terrain features. Those opinions appear in the form of GPS track logs and are mapped as model parameters (prior beliefs) within a *transition matrix*  
   **values within a single row of the transition matrix should sum up to 1	(\*)**

   4.1 likelihood that the lost person traveled towards various directions given the terrain feature based transitional probabilities and known terrain features  
   4.2 Incorporate uncertainty: each transition within the matrix is a continuous Beta distribution → probability value is sampled from it

   4.3 provided a mean and standard deviation, we compute the $\alpha$ and $\beta$    values for the Beta distribution automatically  
   → make sure the transition matrix is still valid (see **(\*)** condition); if invalid, normalize values

5. STATE TRANSITION:  
   Each state is represented as a vector of information about the single hexagonal cell.  
   We assume that state transition follows a first-order Markov process (**might not hold in some real-world scenarios**) → next state only depends on the current state of the lost person.  
   To compute the probability on the next state of the lost person, we need to combine the *topography transition probability* with *vegetation density* and *local slope*. Assuming they are independent from one another (**might not hold in some real-world scenarios**), we combine the three probabilities by taking their product.   
   → since a person can only travel from one cell to one of its neighbors or stay still, the sum of the respective probabilities must be 1 (normalize if necessary).

6. COMPUTE POSTERIOR BELIEFS → update prior belief with new observations to reduce uncertainty (= add a new layer of nodes to the Bayesian network)  
   The model is solved by using an MCMC approximation algorithm as a generation tool; specifically, Gibbs Sampling algorithm with Metropolis-Hastings algorithm inside each iteration.

7. After building the state transition matrix by sampling once from each Beta distribution, generate the PRIOR PREDICTIVE PROBABILITY DISTRIBUTION by multiplying the state of the transition matrix for each time interval → see probability changes **as time progresses**.

**EVALUATION:**  
Synthetic data based on common sense → specification of mean and variance for each, topography, vegetation density and local slope type.  
→ assumption of independence between terrain types → not true, especially for some cases   
[Linee guida Ricerca e soccorso di persone disperse \- CNSAS (2010)][cnsas-2010]   
Figure principali:

- Responsabile di intervento: delegato ufficiale, a capo dell'intervento, si occupa anche di comunicare con enti esterni alle operazioni  
- Coordinatore delle Operazioni di Ricerca e Soccorso: aspetti gestionali e operativi, funzione di supporto al Responsabile  
- Tecnico di ricerca: organizzazione e gestione del CCR (Centro Coordinazione Ricerca \- campo base) → definire zone di ricerca, formazione squadre, mantenimento comunicazioni CCR \- squadre   
- Capo squadra: coordinamento singola squadra, salvaguardia sicurezza della squadra, comunicazioni con il CCR (capacità tecniche e conoscenza della zona)  
- Squadra d'appoggio: rimane reperibile al CCR per intervenire rapidamente in caso di recuperi/incidenti durante la ricerca

**FASI DELL'INTERVENTO:**

1. Prima chiamata e verifiche preliminari:

Iniziano subito le annotazioni nel *Modulo cronologico di intervento*, che contiene tutte le operazioni significative di intervento, organizzate sotto forma di tabella per migliorarne la leggibilità (Vedi allegato D). Tutti i soggetti coinvolti nelle fasi iniziali dell'intervento (costituzione e gestione CCR, raccolta informazioni) devono avere un proprio modulo cronologico.  
In seguito, tutti gli enti ritenuti necessari alle operazioni vengono allertati e fatti arrivare al CCR

2. Raccolta informazioni (FONDAMENTALE)

Fase che va eseguita nel modo più esaustivo possibile prima di iniziare la ricerca ma che va continuamente integrata con nuove informazioni reperite durante la ricerca per affinare la strategia.  
Va designata una persona singola che si occupi delle relazione tra la famiglia del disperso e il CCR \+ un parente stretto/amico che resti al CCR. I colloqui vanno sempre tenuti in luoghi appartati e le informazioni raccolte sul disperso trattate secondo le norme sulla privacy. Vanno inoltre raccolte le generalità di tutti coloro che forniscono informazioni/testimoniano riguardo al disperso.  
L'obiettivo è quello di raccogliere più informazioni possibili sull'aspetto e sullo stato psico-fisico del disperso, accurate e con riferimenti spazio-temporali e a persone specifiche, così come gli ultimi spostamenti e relazioni interpersonali.  
Un breve estratto del *Modulo dati disperso* che risulta dalle informazioni ottenute viene consegnato ai capi squadra al fine di possedere le informazioni necessarie alla ricerca senza incorrere in brecce di privacy.

3. Centro Coordinamento Ricerca (CCR)

va collocato in un luogo predisposto di collegamento telefonico stabile, copertura radio, elettricità, in un ambiente protetto, spazioso e facilmente raggiungibile. È inoltre importante disporre di una fotocopiatrice, nonché della vicinanza di una piazzola per l'elicottero (se necessario) e del punto di scomparsa e la disponibilità di un punto di ristoro per gli operatori.  
Il CCR necessità di una sala operativa, riservata a responsabili e tecnici vari, di una zona di smistamento per l'accoglienza e la raccolta delle generalità di tutti gli operatori, e di una saletta riservata ai colloqui.  
Per quanto riguarda le comunicazioni, il CCR deve disporre di radio, telefono fisso o cellulare, fax, radio portatili.  
Le operazioni sono suddivise in 3 livelli di complessità in base a cui è definito il personale che se ne può occupare o meno.

4. **La Ricerca**

Bisogna sapere in ogni momento, chi e quante persone sono in ricerca, dove stanno cercando,  cosa è già stato fatto e le nuove zone di ricerca.  
Le operazioni avvengono in successivi cicli operativi, suddivisi in una fase di pianificazione e una di perlustrazione. La durata di un ciclo operativi può variare significativamente in base a numerosi fattori, ma in media di tratta di 2-5 ore.  
*Pianificazione*   
Reperimento e preparazione della cartografia: scala non troppo grande (circa 1:10.000 idealmente), altrimenti si perdono i dettagli. Esempi includono tavolette IGM e CTR (Carta Tecnica Regionale) (vedi pagine 14-15 per dettagli). Tutte le cartine vengono preparate con la zona di ricerca evidenziata per ogni squadra.  
*Strategia di ricerca*  
Identificare causa probabile della scomparsa, caratteristiche del disperso, caratteristiche del territorio, condizione meteorologiche, necessità o meno di attrezzature specifiche. Tutte queste considerazioni possono cambiare nel corso della ricerca, permettendo una maggiore focalizzazione della strategia, che va aggiornata e ridefinita ad ogni ciclo operativo.  
*Telefono del disperso*  
È importante che solo il CCR conosca il numero di telefono del disperso. Nel caso in cui questo abbia il telefono con sé, il comportamento da assumere varia in base alla classificazione del disperso (es. Inviare un SMS che dichiari l'avvenimento delle ricerche e inviti a chiamare il 118 SOLO SE è certo che il disperso non si sta intenzionalmente nascondendo, contattare il gestore telefono per individuare la cella a cui l'apparecchio è collegato se ritenuto necessario, eccetera)  
*Zone di ricerca*  
Classificazione in zone primarie, secondarie o escluse in base a probabilità di ritrovamento. La classificazione è soggetta a cambiamenti nelle info e nella strategia di ricerca. È inoltre importante consultare un esperto del luogo durante questa fase.  
Ogni zona deve essere numerata e avere una priorità assegnata.   
*Modalità di ricerca*   
**Ricerca a squadre su percorso**: limitata alle immediate vicinanze del percorso stabilito, è possibile effettuarla su mezzi di trasporto, 3-4 persone a squadra.  
**Ricerca area con cinofilo**: squadra formata dall'operatore con unità cinofila \+ 1 volontario, possibilmente qualcuno che conosce il luogo. Fortemente condizionato dal meteo e precedenti passaggi  
**Ricerca con elicottero**: vaste aree, non ideale in casi di fitta vegetazione, limitata visibilità dovuta al meteo  
**Ricerca in battuta (rastrellamento)**: 10-12 persone, distanza a vista tra un operatore e il successivo.  Mantenimento dell'allineamento durante l'avanzata.   
Ricerca in battuta dall'alto in sicurezza: su aree impervie che richiedono calate in sicurezza per il proseguimento della battuta.   
Ricerca notturna: non uscire dai sentieri, essere provvisti della dovuta illuminazione. Non è da considerarsi definita, potrebbe dover essere ribattuta.  
*Organizzazione squadre e personale*   
Accoglienza al CCR: Raccolta delle informazioni su tutto il personale coinvolto (generalità \+ specializzazione), il responsabile di ogni gruppo deve compilare un modulo dedicato sul momento. Il responsabile di ogni gruppo deve notificare il CCR dell'arrivo e della eventuale cessazione delle attività: nessuno rientra senza che il CCR lo sappia.  
Le squadre vengono formate secondo me modalità di ricerca impiegate e ad ognI capo squadra è affidato un *Modulo di squadra*  
**comportamento della singola squadra**  
Partenza dal CCR: prova radio, comunicare eventuali trasferimenti  
Ricerca: ogni cambiamento va comunicato al CCR; Il capo squadra è tenuto a comunicare la propria posizione di tanto in tanto. Il ritrovamento di qualsiasi oggetto ritenuto collegato alla ricerca va segnalato, fotografato a dovere e rimosso solo se espressamente necessario previa ordine del CCR.  
Fine ricerca: capo squadra comunica la fine della ricerca e la squadra rientra solo su istruzioni esplicite del CCR. Poi il capo squadra fa rapporto al tecnico di ricerca, specificando il grado di accuratezza del lavoro svolto.

5. Ritrovamento, Soccorso e recupero

Segnalare immediatamente al CCR il ritrovamento, preferibilmente non via radio, indicando con precisione la zona di ritrovamento, le condizioni del disperso attraverso codice sanitario e valutando la difficoltà di recupero richiedendo eventualmente l'intervento di Soccorso alpino/118/elicottero.  
Nel caso di ritrovamento di un disperso deceduto, Documentare la scena senza interferire e interpellare gli organi di polizia (possibili conseguenze legali).

6. Chiusura intervento

In genere avviene solo in caso di ritrovamento. Viene ordinato il rientro ordinato delle squadre, che riconsegnato tutto il materiale ricevuto, e poi si procede alla consolidazione della documentazione con i dovuti salvataggi/copie della documentazione e invio dei dati utili per le statistiche.

**Allegato B (pagine 29-34):**  descrive il comportamento tipico del disperso in base a fascia d'età e attitudini particolari, basato su statistiche dovute a interventi precedenti e su cui viene stimato il raggio massimo della zona di ricerca.

**Allegato C (pagina 35):** contiene i criteri di delimitazione delle zone di ricerca (in genere elementi naturali/del paesaggio facilmente individuabili)

[Procedura Operativa per il personale TAS \- VVF, nazionale (2021)][tas-vvf-2021]   
Non è segnalato alcun algoritmo per quanto riguarda la definizione delle zone a maggiore probabilità di ritrovamento del disperso, si tratta di supposizione educate basate su buon senso, esperienze precedenti e l'opinione di psicologi/esperti del campo.

INFO BY AI

1\. Catena di Comando e Organizzazione (Modello Trentino)

In Italia la responsabilità formale della ricerca persone scomparse fa capo al **Commissario del Governo / Prefetto** (Legge 203/2012), ma sul campo l'organizzazione segue una precisa ripartizione operativa:

* **Direttore delle Operazioni di Soccorso (DOS) / Coordinatore Tecnico:** In ambiente montano o impervio, la direzione tecnica delle operazioni sul terreno spetta al **Soccorso Alpino (CNSAS)** (in concorso con il **SAGF** della Guardia di Finanza), mentre i **Vigili del Fuoco** gestiscono il coordinamento generale quando lo scenario è misto (urbano/extraurbano/boschivo) o richiede l'allestimento del posto di comando.  
* **Posto di Comando Avanzato (PCA) / Campo Base:** È il centro nevralgico allestito vicino al **Punto di Ultimo Avvistamento (PUA)** o al ritrovamento dell'auto del disperso. Vi operano:  
  * *Unità di Pianificazione (TAS \- Topografia Applicata al Soccorso):* Gestisce mappe GIS, traccia i percorsi GPS delle squadre e analizza il terreno.  
  * *Unità Comunicazioni:* Gestisce le frequenze radio (es. rete radio della Protezione Civile del Trentino) e i ponti mobili in zone non coperte da segnale cellulare.  
  * *Unità Logistica (Nu.Vol.A. / Protezione Civile):* Supporta i soccorritori con illuminazione, generatori, tende e ristoro.

---

2\. Le Fasi Operative di una Ricerca Reale

**Fase 1: Raccolta Dati e Analisi dello Scenario (Intelligence)**

Prima di muovere le squadre in modo estensivo, si ricostruisce il profilo del disperso:

* **Analisi del soggetto (LPB \- *Lost Person Behavior*):** Si classifica il disperso per categoria (escursionista esperto, fungaiolo, anziano con demenza, cercatore di minerali, suicida). Ogni profilo ha modelli statistici di movimento diversi (es. il fungaiolo lascia i sentieri ed è attratto da impluvi/bosco fitto; l'escursionista tende a seguire crinali o sentieri).  
* **Definizione del PUA / PLS:** Si individuano il *Point Last Seen* (ultimo avvistamento certo) e il *Last Known Point* (ultimo punto noto, es. aggancio cella telefonica, passaggio a un rifugio, auto parcheggiata).  
* **Indagini tecnologiche:** Richiesta dei tabulati telefonici/aggancio celle (tramite Autorità Giudiziaria/Forze dell'Ordine) e impiego di sistemi come **IMSI Catcher** (spesso montati su elicotteri di GDF, VVF o Polizia) per rilevare il segnale del cellulare del disperso anche in assenza di rete.

**Fase 2: Pianificazione e Suddivisione dell'Area (Zoning)**

Gli operatori TAS suddividono l'area di ricerca su base cartografica in **settori o poligoni** delimitati da confini naturali evidenti (sentieri, torrenti, creste, strade forestali) per evitare sovrapposizioni o buchi di ricerca.

* **Assegnazione della POA (*Probability of Area*):** A ogni settore viene assegnata una probabilità statistica che il disperso si trovi lì, in base a orografia, tempo trascorso e profilo del soggetto. Si parte sempre dai settori a più alta POA.

**Fase 3: Ricerca Speditiva (Hasty Search)**

È la prima azione sul campo, rapida e mirata, eseguita da squadre leggere e veloci (spesso tecnici CNSAS/SAGF e unità cinofile molecolari):

* Controllo immediato dei sentieri principali, dei punti panoramici, dei rifugi/bivacchi, delle aree di sosta e dei punti critici (salti di roccia, canaloni impervi sotto i sentieri).  
* Sorvolo con **elicottero** (dotato di termocamere e sistema RECCO) e **droni (SAPR)** con sensori termici/ottici per ispezionare pareti, canaloni o aree aperte.

**Fase 4: Ricerca Sistematica (Battuta a Pettine)**

Se la ricerca speditiva non dà esito, si passa alla ricerca estensiva impiegando anche i **Vigili del Fuoco Volontari** e i volontari della **Protezione Civile**:

* **Squadre in linea (a pettine):** Gli operatori avanzano in fila mantenendo una distanza visiva reciproca costante (che varia da pochi metri nel bosco fitto a 15-20 metri in campo aperto) per garantire una copertura totale del settore.  
* **Impiego Unità Cinofile:**  
  * *Cani da superficie:* Lavorano sciolti battendo il vento per intercettare il cono d'odore umano.  
  * *Cani molecolari (Mantrailing):* Partono da un indumento del disperso (testimone olfattivo) dal PUA per seguirne la traccia specifica.

**Fase 5: Valutazione della POD (*Probability of Detection*) e Riprogettazione**

Al rientro al PCA, ogni squadra scarica la **traccia GPS** sul sistema cartografico centrale:

* Il caposquadra dichiara la **POD**, ovvero la percentuale di affidabilità con cui l'area è stata bonificata (es. 80% in bosco pulito, 40% in presenza di mughi fitti e buio).  
* Se il soggetto non viene trovato, i dati confluiscono nella pianificazione del turno successivo, ricalcolando le probabilità (**teorema di Bayes applicato al SAR)** per decidere se ribattere un settore con bassa POD o allargare il raggio di ricerca.

---

1. **Manuale "Lost Person Behavior" di Robert J. Koester:** È lo standard internazionale usato dai coordinatori SAR (inclusi CNSAS e VVF) per calcolare le distanze statistiche percorse dai dispersi in base all'età, allo scopo dell'uscita e all'ambiente.  
2. **Legge 14 novembre 2012, n. 203:** La norma quadro italiana che disciplina la ricerca delle persone scomparse e istituisce i Piani Provinciali.  
3. **Sistema ICS (*Incident Command System*):** Il modello organizzativo gerarchico su cui si basa la gestione dei Posti di Comando Avanzati in emergenza.

Il Coordinamento Operativo sul Campo (Ripartizione delle Competenze)

A differenza di altre regioni italiane, in Trentino la legge provinciale e i protocolli d'intesa definiscono chiaramente chi assume la direzione tecnica delle operazioni sul terreno in base allo **scenario geografico**:

| Scenario di Ricerca | Ente Coordinatore Tecnico | Enti in Concorso e Supporto |
| ----- | ----- | ----- |
| **Ambiente montano, impervio o ipogeo** (sentieri, pareti, boschi ripidi, forre) | **CNSAS** (Soccorso Alpino e Speleologico Trentino) in stretto raccordo con il **SAGF** (Soccorso Alpino Guardia di Finanza) | Vigili del Fuoco (Permanenti e Volontari), Protezione Civile (Nu.Vol.A.), Nucleo Elicotteri PAT |
| **Ambiente antropizzato o extraurbano non impervio** (centri abitati, fondovalle, aree periurbane, corsi d'acqua) | **Corpo Vigili del Fuoco** (Permanenti di Trento e Volontari territorialmente competenti) | CNSAS, Protezione Civile, Forze dell'Ordine, Croce Rossa |
| **Scenario misto o esteso** (es. persona scomparsa da un paese ai piedi delle montagne) | **Coordinamento congiunto** (VVF \+ CNSAS \+ SAGF) sotto la regia del Commissariato del Governo | Tutte le componenti del sistema provinciale |

---

3\. Struttura del Posto di Comando Avanzato (PCA)

Il **PCA** (spesso allestito utilizzando i mezzi mobili di comando dei Vigili del Fuoco o tende della Protezione Civile nel punto più vicino e logistico rispetto all'area di ricerca) è il cervello operativo sul campo. Al suo interno operano funzioni ben distinte:

**A. Funzione Comando e Coordinamento (DOS / Responsabile Ricerca)**

* Il **Direttore delle Operazioni di Soccorso (DOS)** dei Vigili del Fuoco e il **Capostazione / Delegato** del Soccorso Alpino prendono le decisioni tattiche congiunte.  
* Validano i piani di ricerca, autorizzano l'invio delle squadre in aree a rischio (es. presenza di orsi, maltempo, terreno instabile) e gestiscono il cambio turni.

**B. Funzione Pianificazione e Cartografia (Sala TAS)**

* Gestita dagli specialisti **TAS (Topografia Applicata al Soccorso)** dei Vigili del Fuoco e dai tecnici cartografi del CNSAS.  
* **Compiti:** Trasformano le informazioni investigative in settori cartografici (GIS), assegnano le aree alle squadre, consegnano i dispositivi GPS precaricati con i confini del settore, e al rientro scaricano i tracciati per aggiornare la mappa della bonifica.

**C. Funzione Operazioni (Gestione Squadre)**

* Coordina l'impiego pratico delle risorse sul terreno:  
  * **Squadre tecniche (CNSAS / SAGF):** Assegnate ai settori impervi, canali, salti di roccia.  
  * **Squadre di battuta (VVF Volontari / Volontari PC):** Assegnate a boschi percorribili, strade forestali, prati.  
  * **Unità Cinofile (UC):** Coordinate da un referente cinofilo che decide dove far lavorare i cani molecolari (partendo dal PUA) e dove i cani da superficie (in base al vento e all'orografia).  
  * **Supporto Aereo (Elicotteri e Droni/SAPR):** Un referente dedicato gestisce lo spazio aereo per evitare interferenze tra elicotteri (Nucleo Elicotteri PAT, GDF, Drago VVF) e droni.

**D. Funzione Logistica e Telecomunicazioni**

* **Gestione Radio:** In Trentino viene attivata una maglia radio dedicata (rete radio digitale TETRA/DMR della Protezione Civile) con eventuali ponti radio mobili per garantire che nessuna squadra perda il contatto con il PCA nelle valli chiuse.  
* **Logistica (Nu.Vol.A. \- Nuclei Volontari Alpini):** Si occupano dell'accoglienza e registrazione (accreditamento) di tutti i soccorritori al loro arrivo, della distribuzione dei pasti, del rifornimento carburante per i mezzi e dell'illuminazione notturna del campo base.

**E. Funzione Rapporti con i Familiari e Media**

* Una figura designata (spesso un funzionario delle Forze dell'Ordine o un ufficiale) mantiene un canale unico e riservato con i familiari del disperso per evitare che informazioni non verificate circolino o che i parenti interferiscano con le operazioni sul campo.  
* La comunicazione con la stampa è centralizzata tramite l'Ufficio Stampa della Provincia o il Commissariato del Governo.

---

CASE STUDY 

Profilo dello Scenario (Case Study)

* **Località:** Zona boschiva tra Malga Marcai e Malga Sassi, nei pressi di Passo Vezzena (TN).  
* **Soggetto:** Cercatore di funghi uscito nel pomeriggio e non rientrato.  
* **Fattori ambientali critici:** Buio imminente, basse temperature notturne, fitta copertura forestale e presenza di migliaia di alberi schiantati al suolo (ostacoli fisici che riducono drasticamente la visibilità e rallentano la progressione a piedi). \[[1][ai-src-1], [2][ai-src-2]\]

---

1\. Attivazione e Catena di Comando (Ore 21:45)

* **Allarme al 112 (CUE):** I familiari segnalano il mancato rientro. La Centrale Unica di Emergenza di Trento classifica l'evento come **ricerca persona in ambiente montano/boschivo**. \[[1][ai-src-1]\]  
* **Attivazione Enti:** Vengono allertate le stazioni territorialmente competenti del **Soccorso Alpino e Speleologico Trentino (CNSAS)**, i **Vigili del Fuoco Volontari** dei corpi locali (Lavarone, Luserna, Vezzena), il **SAGF** (Guardia di Finanza), i **Carabinieri** e il **Nucleo SAPR (Droni)** dei Vigili del Fuoco Permanenti di Trento.  
* **Allestimento del PCA:**  
   Viene istituito il Posto di Comando Avanzato presso un punto logistico accessibile vicino al **PUA (Punto di Ultimo Avvistamento)**, identificato grazie al ritrovamento dell'automobile del disperso parcheggiata lungo la strada forestale.

---

2\. Applicazione del Modello Statistico e Pianificazione TAS

Al PCA, gli operatori **TAS (Topografia Applicata al Soccorso)** e i tecnici del CNSAS incrociano i dati reali con il modello statistico di **Koester** per la categoria *Mushroom Picker (Fungaiolo)*:

* **Definizione dell'area (POA):** I fungaioli statisticamente abbandonano i sentieri battuti per addentrarsi nel bosco fitto o lungo gli impluvi, restando però entro un raggio contenuto rispetto all'auto (50% dei casi entro 1,5–2 km dal PUA). Vengono quindi disegnati settori prioritari ad alta **POA** attorno al parcheggio.  
* **Stima della POD e adattamento tattico:** La presenza degli schianti della tempesta Vaia rende la **POD (Probability of Detection)** delle squadre a piedi molto bassa durante la notte (pericolo di infortuni per i soccorritori e visibilità ridotta a pochi metri). Il PCA decide quindi di affiancare alle squadre di terra un massiccio impiego di **sensori aerei**.

---

3\. Esecuzione delle Operazioni (Notte e Prima Alba)

1. **Ricerca Speditiva (*Hasty Search*) e Unità Cinofile:** Le prime squadre del CNSAS battono i sentieri principali, le strade forestali e i margini delle radure chiamando ad alta voce e utilizzando fari ad alta potenza, supportate dalle **unità cinofile** (che lavorano sfruttando il cono d'odore trasportato dalle brezze notturne).  
2. **Sospensione parziale e ripianificazione:** Con il calare delle temperature e l'impossibilità di attraversare in sicurezza le zone con alberi schiantati al buio, le squadre vengono ritirate dai settori più impervi per evitare rischi agli operatori, mentre il PCA aggiorna le mappe GIS con le tracce GPS scaricate (ricalcolando la POA residua).  
3. **Impiego dei Droni (SAPR) con Termocamere:** Alle prime luci dell'alba (intorno alle 7:00), entrano in azione i **droni dei Vigili del Fuoco** equipaggiati con sensori termici ad infrarossi e ottici. Sorvolando a bassa quota i settori ad alta POA ancora non bonificati tra Malga Marcai e Malga Sassi, la termocamera rileva una **traccia termica anomala** in mezzo alla vegetazione fitta.  
4. **Ritrovamento e Recupero (Ore 7:15):** Il pilota del drone comunica le coordinate GPS esatte al PCA. Una squadra del Soccorso Alpino viene guidata direttamente sul punto, raggiungendo l'uomo — infreddolito ma incolume — e accompagnandolo fuori dal bosco

[Cheryn/sar\_swarm][sar-swarm]: investigation and simulation of search and rescue missions with Particle Swarm Optimisation (PSO) for target searching and Genetic Algorithm (GA) for shortest path planning    
[AhmedHisham1/UAV-Search][uav-search]: drone 2D path planning, object detection and objects geo-localization for search and rescue applications   
[blakenp/SAR-simulation-with-PSO][sar-pso]: search and rescue simulation in a very simplified environment, with Particle Swarm Optimization to optimize parameters to minimize time to save all victims in grid 

[aco-ejor]: https://www.sciencedirect.com/science/article/pii/S0377221722004945
[sar-swarm]: https://github.com/Cheryn/sar_swarm
[uav-search]: https://github.com/AhmedHisham1/UAV-Search
[sar-pso]: https://github.com/blakenp/SAR-simulation-with-PSO
[so-grid]: https://stackoverflow.com/questions/30023763/how-to-make-an-interactive-2d-grid-in-a-window-in-python
[inspire-tn]: https://inspire-geoportal.ec.europa.eu/srv/api/records/p_TN:382c7bc4-d6b5-44ae-ae2c-169f87e63c8a
[medium-pso]: https://medium.com/analytics-vidhya/implementing-particle-swarm-optimization-pso-algorithm-in-python-9efc2eb179a6
[onepetro-aco]: https://onepetro.org/JSR/article/68/02/77/545863/A-Review-of-Improved-Methods-for-Ant-Colony
[gh-aco-search]: https://github.com/search?q=ant+colony+optimization+for+rescue&type=repositories
[sarenv]: https://www.mdpi.com/2504-446x/9/9/628
[byu-uav]: https://scholarsarchive.byu.edu/cgi/viewcontent.cgi?article=1119&context=facpub
[hashimoto]: https://www.nature.com/articles/s41598-022-09502-4
[bayes-lpb]: https://www.researchgate.net/publication/220556911_A_Bayesian_approach_to_modeling_lost_person_behaviors_based_on_terrain_features_in_Wilderness_Search_and_Rescue
[cnsas-2010]: https://www.cnsas.it/wp-content/uploads/2017/05/linee-guida-n.-47-pdf.pdf
[tas-vvf-2021]: https://www.fpcgil.it/wp-content/uploads/2021/07/23.05.2021-DCE-_-_Procedura_Operativa_TAS_RICERCA_PERSONA.pdf
[ai-src-1]: https://www.google.com/goto?url=CAESvgEBxCJF11F7qr0FHOzdf9tV-AsTrhykBrKZJ_u08BwdcGF0DJ7Tk7l8gY9nCF-xpOdGljzBzkneUNgf3Mqg0_xUSTRLZNWOCMsdbmsv34gMU1U_vSRhjZo-8ZaD9rDkudG7hZNBY4nYg30goAqkPx0gtJ1JEpUgjM2e4BJbQo2ZEQvDt9eMNgFG_xfnkswMskZYdJEq_ycONjlHzimA3LMHofDOqauWm3mRJ8P9O3z-QudzPut9vwNL3vwSy-75
[ai-src-2]: https://www.google.com/goto?url=CAES3wEBxCJF1zK79PuYSH0ml9xn2QwsX9XaGuMGIEoHcBRuTn73dIFzIQzO6c-7zO_N1cUYVUYsPBkomJGKK8yHjKFGVnpIX8eyscDV4FA4IJXovJkt_5j88rphalDH1TiChPnHHgpjnSOPAP_s6sMVmxJgEji6tKjfuXWRnQGK6vZy6OI_7AwKNpiBLweOVskrCLrCIqPlPC9pRdQvyUh2ZspSyO6dtCH-RO3KpY5n-49JNsISQ--MGBUsskwln23T8wX-PLk5B3Ju9ixBC-rQxL-tlYpyh9B10FXOljUYiyP7

[image1]: img/papers-image1.png

[image2]: img/papers-image2.png

[image3]: img/papers-image3.png

[image4]: img/papers-image4.png
