# DM automatici: cosa fa Marco

Tutto gratis, una volta sola. Il token non va mai incollato in chat né su file: va solo nel Secret di GitHub.

1. **Account sviluppatore Meta.** Apri https://developers.facebook.com/ col tuo Facebook e, se lo chiede, completa «Registrati come sviluppatore» (gratis).
2. **Crea l'app.** https://developers.facebook.com/apps/creation/ → caso d'uso con Instagram («Gestisci messaggi e contenuti su Instagram»), tipo **Business**, nome «UnemployMan DM», nessun portfolio aziendale. L'app resta in modalità sviluppo: niente App Review (serve solo per app usate da account di altri).
3. **Login con Instagram.** Nel pannello dell'app: Instagram › **API setup with Instagram business login**. Controlla che fra i permessi ci siano `instagram_business_basic`, `instagram_business_manage_comments` e `instagram_business_manage_messages`.
4. **Collega @unemploy_man.** Nella sezione «Generate access tokens» premi «Add account» e accedi con @unemploy_man, concedendo tutti i permessi. Se chiede un ruolo: Ruoli app › Ruoli › Aggiungi persone › **Tester Instagram** › `unemploy_man`, poi accetta l'invito da https://www.instagram.com/accounts/manage_access/ (scheda «Inviti tester») e ripeti.
5. **Accesso ai messaggi.** Nell'app Instagram: Impostazioni › Messaggi e risposte alle storie › Strumenti connessi › **Consenti l'accesso ai messaggi** attivo.
6. **Token nel Secret.** Premi «Generate token» accanto a @unemploy_man (vale 60 giorni; poi si rinnova da solo ogni lunedì). Copialo e scrivi nel prompt di Claude Code `! gh secret set IG_TOKEN --repo <utente>/<repository-delle-guide>`: incolla il token quando lo chiede, non resta da nessuna parte.
7. **Token GitHub per il rinnovo.** https://github.com/settings/personal-access-tokens/new → solo il repository delle guide, permesso **Secrets: Read and write**, scadenza 1 anno. Poi `! gh secret set GH_PAT --repo <utente>/<repository-delle-guide>` e incolla.
8. **Prova vera.** Chiedi a un amico (che non ha ruoli nell'app) di commentare `LOOP` sotto un reel. Il resto lo faccio io: giro di prova, poi giro vero, e controllo che il messaggio gli arrivi (nelle «Richieste» se non ti segue).

Se al passo 8 il messaggio all'amico viene rifiutato per permessi, l'accesso standard non basta per chi non ha ruoli: l'alternativa è l'App Review con verifica dell'attività (lunga ma gratuita), da decidere allora.
