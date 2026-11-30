# Auto Rig Layers (CTRL_DEF) 0.5.2

Questa versione rende più chiara la valutazione del rig, sistema la risoluzione
dell'armatura in casi che prima generavano falsi positivi e aggiunge una guida
integrata in due lingue.

## Rig Score sempre visibile

Il punteggio del rig ora si vede nel pannello Setup anche prima del primo
calcolo: un segnaposto mostra che l'azione esiste, così non serve indovinare
dalla barra degli operatori. Dopo l'esecuzione il punteggio reale lo sostituisce.

Il punteggio resta diviso in 5 categorie, una per riga, invece di una riga
unica compatta: a colpo d'occhio si vede subito quale voce pesa meno.

## Risoluzione dell'armatura più affidabile

La risoluzione dell'armatura attiva segue ora tre vie in ordine: prima il
modificatore Armature di un oggetto selezionato, poi il genitore Armature,
infine la selezione diretta. Prima di 0.5.2, un rig con la mesh attiva e
l'armatura solo come genitore o solo come modificatore poteva non venire
riconosciuto.

Questo chiude tre falsi positivi dell'analisi, che riguardavano i controlli
1.2, 1.4 e 1.5: armature valide venivano marcate come insufficienti quando
l'oggetto attivo non era l'armatura stessa.

## Naming Doctor con mappa persistente

Il Naming Doctor scrive ora la mappa dei rinomini in un file JSON e la mostra
nella sidebar: ogni voce proposta resta visibile e verificabile prima e dopo
l'applicazione. Con una mappa vuota l'operatore non fa nulla e non tocca il
rig: nessun rinominino a vuoto, nessun messaggio d'errore.

## Guida integrata IT/EN

Una guida in 7 passi, in italiano e in inglese, accompagna il primo utilizzo:
dal riconoscimento dei bone DEF_ fino ai controller finiti. È accessibile
dalla sidebar, senza passare dal README.

## Compatibilità e verifica

Compatibile con Blender 4.2 e 5.2 (minimo 4.2.0). La suite di test segna
40 controlli su 40 superati.

## Pacchetto

Artefatto: `dist\ctrl_def-0.5.2.zip` (83.575 byte), SHA256
`7f0ebdee40aea9b3dfc679f395f5352e755f910d7b4f8ad420b6900d4c48e94b`.
Contiene 14 voci: `__init__.py`, `blender_manifest.toml`, `README.md`,
`README.it.md`, `LICENSE` e i 9 moduli di `ctrl_def_mods/`. Il manifest
dichiara `version = "0.5.2"` e `blender_version_min = "4.2.0"`.
