Este é um projeto que visa monitorar dados recebidos de um sensor ultrassônico para prever enchentes ou secas. A pasta @embarcados possui o código do microcontrolador **ESP32 WROOM DA**, código esse que **NÃO DEVE SER ALTERADO SOB NENHUMA HIPÓTESE**. Os dados coletados, aliás, podem não vir apenas do sensor ultrassônico, como também de outros sensores, como temperatura, umidade e de uma bóia.

De forma geral, os dados serão enviados via TCP para um computador cliente, reponsável por recebe-los, guarda-los e processa-los. Como por hora, isso é apenas um protótipo, os parâmetros do sistema serão:

- Caso a velocidade de subida da água seja superior a 6 cm/min, e o nível da água lido pelo sensor estiver a menos de 12 cm, o sistema entende com enchente.
- Se por outro lado, a velocidade de descida da água for superior a 2 cm/min, com o nível da água abaixo de 20 cm do sensor, o sistema entende como seca.

Lembrando que em ambos os casos o sistema da sua previsão, não significa que já estamos em enchente ou seca.

Além disso, o sistema também será responsável por persistir esses dados em algum lugar, e mostrar o histórico de dados recebidos em um gráfico. Como o ESP não registra o momento em que o dado foi coletado, o sistema deve inferir isso, tendo em mãos o momento que a conexão foi estabelecida, e sabendo que a partir desse momento, o ESP coletou os dados a cada 500 ms. A patir dos dados coletados nos últimos 10 segundos, o sistema deve realizar as avaliações descritas anteriormente.

Os parâmetros passados aqui para verificar se é uma enchente ou seca são meramente ilustrativos, e deve ser possível ajustá-los na aplicação.

---

## Estado atual da implementação (para quem for alterar o código)

> Seção acrescentada pela documentação. O texto acima continua sendo a
> especificação original. Guias completos: `receptor/README.md` (uso) e
> `receptor/AGENTS.md` (orientação técnica). O firmware em `embarcado/` é
> intocável e está fora do escopo desta documentação.

### Onde está o programa

Todo o receptor vive em `receptor/`:

```
receptor/
├── src/monitor/          # aplicação (Python + PySide6)
│   ├── domain/           # modelos, regras de enchente/seca, validação
│   ├── infra/            # TCP/parser JSON, inferência de tempo, SQLite
│   ├── services/         # Collector: orquestra socket → banco → avaliação → UI
│   └── ui/               # janela, barra, painel de parâmetros, cartão, gráfico
├── tools/sim_esp.py      # simulador do ESP (cenários e replay de arquivo JSON)
├── examples/             # listas de distâncias prontas
└── tests/                # pytest (não abre GUI)
```

### Como executar e testar

```bash
cd receptor
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
pytest -q
python -m src.monitor
```

Requisitos: Python **3.11+** (`StrEnum`) e PySide6 com QtCharts (`PySide6`
completo). O banco fica em `receptor/data/monitor.db` por padrão; use `--db` ou
`MONITOR_DB` para outro caminho.

Para testar sem hardware, rode `python tools/sim_esp.py --scenario enchente`
(ou `--values-file examples/enchente.json`) e conecte a aplicação em
`127.0.0.1:1024`.

### O que já está implementado

- Cliente TCP assíncrono (`QTcpSocket`) com timeout de 3 s, reconexão a cada 3 s
  e sessões numeradas; o ESP é o servidor na porta 1024.
- Decodificação de **arrays JSON** (`[{"ultrassom": N}, ...]`) com buffer para
  pacotes fragmentados; tolerância opcional à vírgula final do formato antigo.
- Inferência de tempo: modo `index` (`t0 + seq × 500 ms`, padrão) e modo
  `batch` (ancorado na chegada do lote, com monotonicidade).
- Avaliação por mínimos quadrados sobre os últimos 10 s, com limiares estritos,
  descarte de outliers (`<= 0` ou acima de `max_distance_cm` quando configurado)
  e aquecimento de 2 s após conectar.
- SQLite com migrações idempotentes, sessões, amostras, predições (só na troca
  de estado, com snapshot dos parâmetros) e parâmetros editáveis.
- Interface com IP/porta, status, cartão de estado, painel de parâmetros e
  gráfico das últimas 30 amostras (QtCharts, eixo de tempo, inversão opcional).
- Simulador com cenários (`normal`, `enchente`, `seca`, `ruido`, `parado`) e
  replay de uma lista JSON de distâncias (`--values-file`), com `--on-end
  hold|loop|stop` e `--compat json|legacy`.

### Decisões que divergem do texto original (e por quê)

- O firmware envia **um array JSON por lote** (a cada ~3 s), não um JSON por
  amostra; o cliente foi feito para esse enquadramento e para lotes partidos
  entre pacotes TCP.
- Como o ESP não envia horário, a aplicação grava `sample_time_ms` (inferido) e
  `received_at_ms` (chegada). O modo `index` reproduz `t0 + seq × 500 ms`; o
  modo `batch` existe para o caso de perda de amostras.
- Os limiares padrão continuam 6 cm/min & 12 cm (enchente) e 2 cm/min & 20 cm
  (seca), mas são ajustáveis e persistem no banco.
- O estado mostrado é uma **previsão de tendência**, conforme a especificação.

### Cuidados ao alterar o código

- Sinais Qt que carregam epoch em milissegundos precisam de `"qint64"`
  (`EspClient.session_started` e `EspClient.frame_received`); `int` estoura em
  32 bits.
- Tudo roda no thread principal do Qt; não adicione I/O bloqueante nem threads.
- `HydroParams` é a fonte dos defaults; bancos já criados **não** recebem novos
  defaults automaticamente (a semeadura só ocorre para chaves ausentes).
- `sample_time_ms` deve ser sempre crescente; `seq`/`batch_seq` reiniciam por
  sessão.
- A avaliação nunca cruza sessões e ignora outliers.
- A porta TCP aparece na barra e no painel de parâmetros; no “Aplicar” a porta
  da barra prevalece.
- Mudou o schema? Incremente `SCHEMA_VERSION` em `infra/repository.py` e escreva
  a migração.
- Atualize `README.md`, `AGENTS.md` e esta seção quando o comportamento mudar.