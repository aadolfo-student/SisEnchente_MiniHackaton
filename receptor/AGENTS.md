# AGENTS.md — orientação para agentes de IA

Este arquivo descreve o **estado atual** do receptor e o que um agente precisa
saber antes de mexer no código. Documentação para humanos: `README.md`.
Especificação original: `../plan/main.md`. Plano de implementação: `../plan/plano.md`.

---

## 1. Objetivo do projeto

Aplicação desktop em Python/PySide6 que atua como **cliente TCP** de um ESP32
com sensor ultrassônico. Ela:

1. conecta ao ESP no IP informado pelo usuário (porta 1024);
2. recebe lotes JSON de distâncias, infere o instante de cada coleta e grava em
   SQLite;
3. calcula a tendência dos últimos 10 s e classifica em **enchente**, **seca**,
   **normal** ou **indeterminado**;
4. mostra o estado atual e um gráfico das últimas 30 amostras;
5. permite ajustar os limiares de detecção pela interface (persistidos no banco).

O sistema **prevê tendência**; não declara que a enchente/seca já ocorreu.

## 2. Restrições rígidas

- **`../embarcado/` é intocável.** Não edite, não reescreva, não documente o
  firmware. O contrato observável é descrito abaixo (§4).
- **`../plan/main.md`** é a especificação original do desafio; a seção anexada no
  final resume o estado da implementação. Não reescreva o texto original.
- **`../plan/plano.md`** é o plano v0.4. Ele está **parcialmente desatualizado**
  (ver §9); a fonte da verdade é este repositório + `README.md`.
- Não altere assinaturas públicas sem atualizar chamadas e testes.
- Interface e textos ao usuário em **português do Brasil**; identificadores de
  código em inglês.

## 3. Como rodar e testar

```bash
cd receptor
python -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt

pytest -q                 # não exige display/Qt
python -m src.monitor     # exige ambiente gráfico
```

Simulador (não precisa de hardware):

```bash
python tools/sim_esp.py --scenario enchente
python tools/sim_esp.py --values-file examples/enchente.json
# em outro terminal: python -m src.monitor  -> 127.0.0.1:1024
```

Requisitos: Python **>= 3.11** (`StrEnum`), `PySide6>=6.7,<7` com QtCharts
(meta-pacote `PySide6`, não `PySide6-Essentials`).

## 4. Contrato do dispositivo (perspectiva do receptor)

O ESP32 é o **servidor** TCP na porta **1024**; este app é o cliente.

- Coleta a cada **500 ms**; envia **lotes a cada ~3 s** (fila de 16).
- Cada lote é um **array JSON estrito** de objetos:

  ```json
  [
    {"ultrassom": 37},
    {"ultrassom": 36}
  ]
  ```

- Pode haver fila vazia (`[]`) e fragmentação TCP em qualquer byte.
- O firmware **não envia timestamp**, unidade nem ack; o cliente não deve enviar
  nada.
- Em queda de conexão, o firmware **descarta** o que foi coletado na falha e,
  ao reconectar, começa uma nova sequência lógica.
- O firmware espera o primeiro cliente antes de iniciar a amostragem; logo
  `t0 ≈ instante do TCP conectado`.

O parser mantém compatibilidade com o formato antigo (vírgula final antes de
`]`), mas o formato atual é JSON válido. O simulador só emite o formato antigo
com `--compat legacy`.

## 5. Mapa do código

```
receptor/src/monitor/
├── config.py            constantes (timeouts, warmup, buffer), now_ms(), caminho do banco
├── __main__.py          parsing de --db + QApplication + wiring
├── domain/
│   ├── models.py        Sample, HydroParams, Evaluation, enums (status, estado, modo)
│   └── hydrology.py      mínimos quadrados, evaluate(), validate_params()
├── infra/
│   ├── parser.py         FrameReader: buffers, profundidade de colchetes, sanitização legada
│   ├── timestamps.py     SampleClock: modos index/batch + monotonicidade
│   ├── tcp_client.py     EspClient(QTcpSocket): conexão, retry, sessão, emissão de lotes
│   └── repository.py     SQLite: schema, migrações, settings, amostras, predições
├── services/
│   └── collector.py      Collector: liga cliente -> relógio -> banco -> avaliação -> UI
└── ui/
    ├── main_window.py    composição, statusbar, atalhos de sinal
    ├── connection_bar.py IP/porta/validação/status/frescor
    ├── settings_panel.py parâmetros + aplicar/restaurar
    ├── state_card.py     cartão colorido do estado
    └── history_chart.py  QtCharts: linha, eixo de tempo, 30 pontos, inversão do Y
```

Fluxo: `QTcpSocket.readyRead → FrameReader.feed → EspClient.frame_received →
Collector._on_frame_received → SampleClock.next_batch → Repository.insert_batch →
evaluate → prediction (só na troca de estado) → sinais Qt → widgets`.

### 5.1 Threading

Tudo roda no **thread principal do Qt** (socket, SQLite, avaliação, gráfico).
Não introduza `threading`/`asyncio` nem chamadas bloqueantes; o SQLite é aberto
com `check_same_thread=True` e é usado apenas nesse thread.

### 5.2 Sinais

- Sinais que carregam **epoch ms** usam `"qint64"`:
  `EspClient.session_started` (3º arg) e `EspClient.frame_received` (2º arg).
  Se voltarem a ser `int`, ocorre `OverflowError` do libshiboken (32 bits).
- `Signal(list)` transporta `list[Sample]`/`list[float]`; `Signal(object)` leva
  `HydroParams`/`Evaluation`.
- `Collector` reemite os sinais do cliente; a UI nunca fala com `EspClient`.

## 6. Invariantes que não devem quebrar

- `sample_time_ms` é sempre **estritamente crescente** dentro da sessão.
- `seq` e `batch_seq` reiniciam em 0 em cada `connection` nova.
- A avaliação usa **somente amostras da sessão corrente** e ignora
  `is_outlier`.
- Limiares são estritos (`>`/`<`); igualdade não dispara.
- `evaluate` usa mínimos quadrados, não `(último − primeiro)`.
- `distance_cm` é **distância até a água**: menor = água mais alta;
  `rise_rate = −slope × 60`.
- Predição persistida apenas quando o estado muda (primeira avaliação sempre
  grava se houver amostra).
- `settings` é semeada apenas para chaves ausentes; bancos existentes preservam
  os valores do usuário.
- Ao conectar, o gráfico é limpo (só sessão corrente); ao abrir o app, carrega
  as últimas 30 amostras da sessão mais recente.
- Aquecimento de 2 s após conectar: sem publicar predição (cobre lote inicial
  defasado de reconexão).

## 7. Onde alterar cada coisa

| Mudança | Arquivos |
|---------|----------|
| Novos parâmetros / defaults | `domain/models.py` (`HydroParams`), `hydrology.py` (`validate_params`), `ui/settings_panel.py` (ranges), `infra/repository.py` (`params_to_dict` / `params_from_mapping`) |
| Nova regra de detecção | `domain/hydrology.py::evaluate` + testes em `tests/test_hydrology.py` |
| Novo campo do sensor | `infra/parser.py` (decodificação), `domain/models.py`, DDL/migração em `repository.py`, UI |
| Mudança de schema | `infra/repository.py`: incremente `SCHEMA_VERSION` e adicione migração/DDL; o DDL usa `IF NOT EXISTS` |
| Novo comando/flag | `__main__.py` (app) ou `tools/sim_esp.py` |
| Novo widget | `ui/` + fiação em `ui/main_window.py` |
| Reconexão/timeouts | `config.py` + `infra/tcp_client.py` |

## 8. Testes e verificação

- `tests/test_parser.py`: JSON, fragmentação byte a byte, múltiplos lotes,
  lixo no prefixo, colchetes em string, JSON inválido, buffer estourado, vírgula
  legada.
- `tests/test_timestamps.py`: modos `index`/`batch`, monotonicidade, `reset`,
  `reconfigure`.
- `tests/test_hydrology.py`: inclinação, cenários de enchente/seca/normal,
  limiar estrito, outlier, janela, validação.
- `tests/test_repository.py`: migração idempotente, sessão, lote, unicidade de
  `(connection_id, seq)`, parâmetros, snapshot da predição.
- `tests/test_simulator.py`: frames `json`/`legacy`, políticas `hold/loop/stop`,
  parser do cliente consumindo ambos, exemplos.

A GUI não tem teste automatizado. Verificação manual: rodar o simulador e
conferir cartão/gráfico/DB (§3).

## 9. Dívidas e inconsistências conhecidas

1. `../plan/plano.md` cita caminhos `src/`, `tools/` na raiz do repositório;
   o código real está em `receptor/`.
2. O plano fala em `--compat firmware|strict`; a implementação usa
   `--compat json|legacy` (json é o padrão).
3. O plano (§0/A4) ainda trata a vírgula final como pendência; o firmware já
   envia JSON estrito. A tolerância ficou como compatibilidade.
4. `esp_port` aparece na barra de conexão e no painel de parâmetros. No
   “Aplicar”, a porta da barra prevalece (`MainWindow._on_apply_params`).
5. `config.FLUSH_PERIOD_MS` não é usado pelo código (constante de referência).
6. `Collector.is_active/last_sample_ms/sample_count/batch_count` são API de
   leitura não consumida pela UI atual.
7. O helper `tests/test_parser.py::firmware_frame` gera o formato antigo por
   padrão (mantido para os testes de tolerância).
8. Não há validação automática de import das APIs do QtCharts (ex.:
   `setReverse`); um erro de bind só aparece ao abrir a GUI.

## 10. Convenções de documentação

- Docstrings no padrão PEP 257, frase imperativa curta, acima da definição.
- Comentários apenas onde o “porquê” não é óbvio (ex.: qint64, vírgula legada,
  aquecimento, arredondamentos).
- Não documente `../embarcado/`; referencie apenas o contrato de rede.
- Ao mudar comportamento, atualize `README.md`, este `AGENTS.md` e a seção
  anexada em `../plan/main.md`.
