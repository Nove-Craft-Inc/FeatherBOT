# Feather Bot Add-On to FeatherPanel

Feather Bot es un bot de Discord que recompensa la actividad real de la comunidad con **una moneda** configurada usando BillingCore de FeatherPanel.

El objetivo es simple: participar en el servidor, reclamar recompensas diarias, conversar en los canales correctos y estar activo en voz para avanzar de nivel y ganar monedas.

## Que puedes conseguir

- **VoryxCoins** acreditadas directamente en tu cuenta de VoryxHost Control Panel.
- **Recompensa diaria** con racha progresiva.
- **XP de chat** por mensajes validos.
- **XP de voz** por minutos validos en canales permitidos.
- **Recompensas QOTD** por participar en la pregunta del dia.
- **Shiritori** comunitario con ranking y premios controlados.
- **Niveles de progreso** para chat y voz.
- Una tarjeta visual con tu progreso usando `/level`.
- Premios de XP por eventos, sorteos o recompensas del staff.

## Primer paso: vincular tu cuenta

Antes de ganar VoryxCoins necesitas vincular tu Discord con tu cuenta de VoryxHost Control Panel.

Usa:

```text
/link
```

El bot buscara primero una cuenta de VoryxHost Control Panel que ya tenga tu
Discord conectado desde el panel. Si no la encuentra, te ofrecera usar la
verificacion por email como segundo metodo.

Cuando confirmes el enlace, tu cuenta quedara vinculada y ya podras usar las recompensas.

Si no recibes el email:

- Revisa spam/correo no deseado.
- Asegurate de escribir exactamente tu usuario de VoryxHost Control Panel.
- Pide ayuda al staff si el enlace vencio.

## Comandos para usuarios

### `/link`

Vincula tu cuenta de Discord con VoryxHost Control Panel.

```text
/link
```

The command first checks the Discord connection already verified in
VoryxHost Control Panel. If that is not available, use the email verification
button and enter your panel username.

### `/balance`

Muestra tus VoryxCoins actuales.

```text
/balance
```

El bot consulta tu saldo en VoryxHost Control Panel y lo muestra en Discord.

### `/daily`

Reclama tu recompensa diaria.

```text
/daily
```

Puedes reclamar una vez por dia. Si reclamas varios dias seguidos, mantienes tu racha.

### `/level`

Muestra tu tarjeta de progreso.

```text
/level
```

La tarjeta incluye:

- Avatar y nombre.
- Nivel de chat.
- Progreso de chat.
- Nivel de voz.
- Progreso de voz.
- Proxima recompensa de cada categoria.

### `/rewardinfo`

Muestra tus reglas actuales de recompensa segun tu propio progreso.

```text
/rewardinfo
```

Incluye cada cuantos mensajes o minutos recibes VoryxCoins, cuanto paga tu nivel actual y cuanto falta para el siguiente pago.

### `/shiritori`

Juego comunitario de cadena de palabras en español.

```text
/shiritori reglas
/shiritori estado
/shiritori ranking
```

El staff puede iniciar y terminar partidas oficiales:

```text
/shiritori iniciar
/shiritori terminar
```

Cada partida se juega dentro de su propio hilo. La palabra nueva debe comenzar con la ultima letra de la palabra anterior.

## Como ganar VoryxCoins

### Recompensa diaria

Usa `/daily` cada dia para recibir VoryxCoins.

La recompensa depende de la configuracion del servidor y de tu racha. Si saltas un dia, la racha puede reiniciarse.

### Actividad por chat

Puedes ganar progreso escribiendo mensajes validos en el canal configurado por el servidor.

Reglas principales:

- Debes tener la cuenta vinculada.
- Solo cuentan mensajes en el canal permitido.
- No cuentan mensajes de bots.
- El mensaje debe tener contenido.

Cada cierta cantidad de mensajes validos recibes VoryxCoins. Tambien subes de nivel de chat con el tiempo.

La economia de chat es progresiva: al inicio puedes recibir **15 VoryxCoins**
por lote de mensajes validos. La recompensa aumenta con el nivel hasta un
maximo de **50 VoryxCoins** por lote. Subir de nivel tambien entrega un bonus
separado.

### Pregunta del dia QOTD

Cuando el servidor publica una pregunta del dia, puedes responder dentro del hilo de esa pregunta para recibir VoryxCoins.

Reglas principales:

- Debes tener la cuenta vinculada.
- Solo cuenta responder dentro de un hilo del canal QOTD configurado.
- Solo cuenta tu primera participacion en cada hilo.
- Solo cuenta durante las primeras 12 horas desde que se creo el hilo.
- No cuentan mensajes de bots ni mensajes vacios.

La recompensa configurada es de **100 VoryxCoins** por participacion valida.

### Shiritori

En una partida oficial:

- Debes tener tu cuenta vinculada.
- Solo se permite una palabra española por mensaje.
- La palabra debe tener al menos 3 letras.
- Debe comenzar con la ultima letra de la palabra anterior.
- No se pueden repetir palabras.
- Un usuario no puede jugar dos turnos consecutivos.
- La partida termina si pasan 45 segundos sin una respuesta valida.

Las recompensas se calculan al terminar la partida y solo se activan con al menos 3 participantes distintos:

- 5 VoryxCoins por cada 10 palabras validas.
- 15 VoryxCoins para el ganador.
- Tope diario de 30 VoryxCoins por usuario.

Word validation uses the bundled Spanish `pyspellchecker` dictionary first.
Words missing from the local dictionary are checked against Spanish Wiktionary
and cached in the database, so the same word does not require another network
request. Staff entries in the Shiritori dictionary still override all automatic
validation.

```dotenv
SHIRITORI_WIKTIONARY_ENABLED=true
SHIRITORI_DICTIONARY_TIMEOUT_SECONDS=5
```

If Wiktionary is temporarily unavailable, the bot asks the player to retry
instead of permanently caching the word as invalid.

### Actividad por voz

Puedes ganar progreso estando activo en canales de voz permitidos.

Reglas principales:

- Debes tener la cuenta vinculada.
- Solo cuentan canales de voz permitidos.
- No cuentan bots.
- No cuenta estar solo en el canal.
- No cuenta estar ensordecido/deafened.
- El progreso se cuenta por minutos validos.

Cada cierta cantidad de minutos validos recibes VoryxCoins. Tambien subes de nivel de voz con el tiempo.

## XP de eventos y sorteos

El staff puede entregar XP manualmente como premio.

Por ejemplo:

```text
500 XP VoryxRewards
```

## Integrated giveaways

Staff members can create giveaways that validate linked accounts, levels, and
an optional required role. Winners receive a DM and must claim the prize within
4 hours. Unclaimed prizes are automatically rerolled.

```text
/giveaway create
/giveaway end
```

When creating a giveaway, staff members configure:

- Title.
- VoryxCoins awarded to each winner.
- Duration with short units like `30m`, `2h`, `1d12h`, or `45s`.
- Number of winners.
- Optional minimum chat and voice levels.
- An optional required role.

Users enter through the button on the giveaway message. Requirements are
validated when entering and again before selecting winners. Winners claim the
prize from the DM button. Roles configured in `GIVEAWAY_BYPASS_ROLE_IDS`
bypass level and required-role checks, but a linked account is still required
so the prize can be delivered.

## Server boost reward

When a linked member starts boosting the Discord server, VoryxRewards grants
**1,500 VoryxCoins** once for that boost period. The amount can be changed with:

```dotenv
BOOST_REWARD_AMOUNT=1500
```

Set `BOOST_REWARD_CHANNEL_ID` to publish a thank-you embed in a server channel.
Leave it empty to notify only the booster by direct message.

The bot requires the **Server Members Intent** in Discord Developer Portal to
detect boost status changes.

Ese XP puede aplicarse a:

- Chat
- Voz
- Ambas categorias

El XP aumenta tu progreso y puede ayudarte a subir de nivel. No entrega VoryxCoins retroactivas automaticamente.

## Comandos de staff

Estos comandos requieren permisos de administracion del servidor.

### `/addxp`

Agrega XP de progreso a un usuario.

```text
/addxp usuario:@usuario cantidad:500 categoria:chat
/addxp usuario:@usuario cantidad:500 categoria:voice
/addxp usuario:@usuario cantidad:500 categoria:both
```

Categorias:

- `chat`: suma XP como mensajes validos.
- `voice`: suma XP como minutos validos de voz.
- `both`: suma la misma cantidad a chat y voz.

### `/maintenance`

Activa o desactiva el modo mantenimiento.

```text
/maintenance on
/maintenance off
```

Cuando esta en `on`, se pueden aplicar bypass de pruebas configurados por el servidor.

Cuando esta en `off`, todos los usuarios pasan por las reglas normales de validacion.

### `/validarlink`

Valida si un usuario de Discord tiene una cuenta de VoryxHost Control Panel vinculada.

```text
/validarlink usuario:@usuario
```

Muestra el usuario de VoryxHost Control Panel vinculado, el metodo de vinculacion y las fechas registradas.

### `/resetprogress`

Resetea progreso o registros de recompensa de un usuario.

```text
/resetprogress usuario:@usuario area:qotd
```

Areas disponibles: `chat`, `voice`, `daily`, `qotd`, `shiritori`, `link` y `all`.

### Administracion de Shiritori

El staff puede aceptar o bloquear palabras para corregir el diccionario:

```text
/shiritori palabra accion:aceptar palabra:ejemplo
/shiritori palabra accion:bloquear palabra:ejemplo
```

## Buenas practicas para usuarios

Para ganar recompensas de forma normal:

- Vincula tu cuenta una sola vez.
- Participa en conversaciones reales.
- Evita enviar mensajes repetidos.
- En voz, participa con otras personas en canales permitidos.
- Responde los QOTD dentro del hilo correspondiente.
- Reclama tu `/daily` todos los dias si quieres mantener racha.

El sistema esta pensado para recompensar actividad real, no spam.

## Problemas comunes

### No puedo usar `/daily`

Probablemente no tienes la cuenta vinculada. Usa:

```text
/link panel_username
```

### No me llega el email de confirmacion

Revisa spam/correo no deseado. Si sigue sin llegar, contacta al staff.

### Mi mensaje no subio progreso

Puede pasar si:

- Escribiste en un canal que no cuenta.
- El mensaje no tenia contenido.
- Tu cuenta no esta vinculada.

### No recibi la recompensa QOTD

Puede pasar si:

- Respondiste fuera del hilo del QOTD.
- Ya habias participado en ese hilo.
- El hilo tiene mas de 12 horas.
- Tu cuenta no esta vinculada.

### Mi voz no subio progreso

Puede pasar si:

- Estas en un canal que no cuenta.
- Estas solo.
- Estas ensordecido/deafened.
- Tu cuenta no esta vinculada.

## Resumen rapido

1. Usa `/link panel_username`.
2. Confirma el email.
3. Reclama `/daily`.
4. Conversa en los canales validos.
5. Responde los QOTD activos.
6. Participa en voz con otros usuarios.
7. Revisa tu progreso con `/level`.
8. Usa tus VoryxCoins desde VoryxHost Control Panel.





DELETE FROM linked_accounts WHERE discord_user_id = '744344345167134800';

DELETE FROM link_requests WHERE discord_user_id = '744344345167134800';
