# Plano — Monitor de Enchentes e Secas (cliente Python)

> Documento de planejamento. Fonte da descrição do sistema: [`plan/main.md`](./main.md).
> Código do microcontrolador: `embarcado/embarcado.ino` e `embarcado/fila_dados.ino` — **somente leitura, não alterar**.
> Versão do firmware considerada: revisão **v3** — descarte da fila somente em falha de conexão (corrigido) e lote em JSON com **vírgula final pendente** (v0.3 deste plano).

---

## 0. Estado da revisão do firmware (v3)

Situação do firmware atual (`embarcado/embarcado.ino`):

1. **Descarte da fila corrigido.** `clear(&fila)` agora é condicional ao flag `conexao_perdida`, marcado só quando o WiFi cai ou o cliente TCP some (linhas 112–128):

   ```c
   char conexao_perdida = 0;

   while(WiFi.status() != WL_CONNECTED) { conexao_perdida = 1; ... }
   while(!cliente.connected())          { conexao_perdida = 1; ... }

   if(conexao_perdida){ clear(&fila); }
   ```

   Efeitos no cliente:
   - não há mais limpeza periódica → cada lote traz ~6 amostras (2/s) e a fila de 16 não transborda no ciclo de 3 s;
   - o modo **`index`** (`t0 + seq×500 ms`) volta a ser válido, pois as amostras são contínuas;
   - na reconexão a fila é limpa → sem backlog; `t0 = TCP conectado` continua um bom âncora (D5).

2. **A vírgula final do JSON continua presente** (linhas 142–150): o loop imprime `},\n` para **toda** amostra, inclusive a última, antes de fechar com `]`. `json.loads()` ainda falha (`Expecting value`). **É o único bloqueio restante no protocolo** — o plano mantém a sanitização (D11), então o cliente funciona, mas o firmware ainda não produz JSON estrito. Ponto aberto **A4**.

3. **Detalhe cosmético**: `LED` (GPIO 4) recebe `digitalWrite` sem `pinMode(4, OUTPUT)` no `setup()`; no ESP32 o pino permanece entrada e o LED provavelmente não acende. Não afeta o protocolo.

4. **Corrida residual na reconexão** (baixa probabilidade): entre o novo `server.available()` e o `clear`, o `enviar_dados` pode drenar o que sobrou da falha para o cliente novo. O primeiro lote da sessão pode conter valores antigos; a janela de 10 s dilui e a UI não publica predição durante o aquecimento (§6.4, R11).

---

## 1. Objetivo

Construir uma aplicação **desktop com interface gráfica em Python** que simule/implemente o lado cliente do sistema descrito em `plan/main.md`:

1. Conecta-se ao ESP32 por **TCP**, no IP informado pelo usuário (porta padrão **1024**).
2. Recebe os lotes JSON de leituras do sensor ultrassônico, **infere o instante de cada coleta** e as persiste em **SQLite**.
3. Avalia os **últimos 10 s** de dados para prever tendência de **enchente** ou **seca**, com **parâmetros ajustáveis** pela interface.
4. Exibe o **histórico das últimas 30 coletas** (30 amostras → 15 s nominais) em um **gráfico de linha**.

A aplicação **prevê tendência**, não declara que a enchente/seca já ocorre (conforme `plan/main.md`).

---

## 2. Escopo

### 2.1 Dentro do escopo

- GUI desktop (PySide6 / Qt 6) com: conexão, painel de parâmetros, cartão de estado e gráfico.
- Cliente TCP com framer de **arrays JSON** tolerante a vírgula final, lote partido entre pacotes e lote vazio; reconexão automática.
- Inferência de timestamps com **dois modos** (`index` padrão e `batch` alternativo) e sessões de conexão.
- Persistência em SQLite (amostras, lotes, sessões, predições, parâmetros) com migrações.
- Motor de avaliação (regressão linear sobre a janela) + testes unitários.
- **Simulador TCP do ESP32 (`tools/sim_esp.py`)** com dois modos: cenários sintéticos e **replay de uma lista JSON de distâncias fornecida pelo usuário**.

### 2.2 Fora do escopo

- Qualquer alteração no firmware `embarcado/`.
- Envio de comandos/configuração ao ESP (o firmware não lê dados do socket).
- Múltiplos dispositivos simultâneos, autenticação, alarme sonoro, notificações.
- Deploy/web/mobile. Empacotamento em executável (`.exe`/AppImage) fica para depois.
- Temperatura/umidade/bóia: o firmware atual envia **apenas** `ultrassom`; o schema é preparado para extensão, mas não há UI para esses campos agora.

---

## 3. Decisões e premissas

| # | Tema | Decisão | Justificativa |
|---|------|---------|---------------|
| D1 | Sentido da conexão | O **ESP é servidor TCP** (`WiFiServer server(1024)`); a aplicação é **cliente** e conecta em `IP:porta`. | `embarcado.ino` linhas 21 e 66–69. |
| D2 | "Últimas 30 coletas" | **30 amostras** de 500 ms nominais (15 s) no gráfico. | Amostra = coleta do ESP; intervalo definido em `plan/main.md` e no firmware. |
| D3 | Framework GUI | **PySide6** (Qt 6) + `PySide6.QtCharts`. | Escolha do usuário; `pip install PySide6` traz QtCharts via `PySide6-Addons`. |
| D4 | Unidade de recepção | Cada mensagem do ESP é um **array JSON** de objetos `{"ultrassom": N}`; um array = um **lote** (`batch_seq`). | Firmware revisado. |
| D5 | Falha de conexão | O firmware **descarta** a fila ao reconectar → não existe backlog; nova sessão reinicia a numeração. | Firmware revisado (`clear(&fila)` em `verificar_conexao`). |
| D6 | Rede/threads | `QTcpSocket` no **thread principal** (sinais Qt); SQLite também no thread principal; sem `threading`. | Elimina corrida e o problema de SQLite entre threads; 2 amostras/s são triviais. |
| D7 | Granularidade da predição | Avaliação após **cada lote** recebido, sobre a janela deslizante de 10 s; persistir apenas **mudança de estado**. | Evita inflar o banco; UI mostra o valor corrente. |
| D8 | Formato do banco | Datas em **epoch ms (INTEGER)**; parâmetros em tabela `key/value`. | Comparação/ordenação simples, sem ambiguidade de fuso; parâmetros extensíveis. |
| D9 | Amostra inválida | `distance_cm <= 0` é **sempre** inválida; se `max_distance_cm > 0`, também `> max_distance_cm`. `is_outlier = 1` → **mostrada no gráfico** e **excluída** do cálculo. Padrão `max_distance_cm = 0` (sem teto). | Não descartar leituras legítimas de instalações profundas (timeout do firmware = 500 ms); `0` é o sinal de timeout. |
| D10 | Timestamp | Padrão `index` (`t0 + seq×intervalo`), fiel a `plan/main.md`; `batch` (âncora no instante de chegada do lote + monotonicidade) disponível como alternativa. | Com o `clear` corrigido (§0.1) as amostras são contínuas e o modo `index` é exato. `batch` cobre perda de amostras por socket bloqueado. |
| D11 | JSON inválido por vírgula final | Sanitizar `,\s*[\]}]` antes de `json.loads`; registrar aviso (uma vez por sessão). Nunca derrubar a conexão. | Formato atual do firmware (§0.2). |
| D12 | Estado inicial do gráfico | Ao abrir, carrega as últimas 30 amostras do banco (sessão mais recente); ao **conectar**, o gráfico é reiniciado e passa a mostrar apenas a sessão corrente. | Evita ligar pontos de sessões diferentes, com horas de distância. |
| D13 | Reprodução pelo simulador | `--values-file arquivo.json` consome um valor por amostra, no intervalo configurado; fim da lista controlado por `--on-end hold/loop/stop` (padrão `hold`). | Requisito novo do usuário. |

### 3.1 Premissas que precisam de confirmação

- **A1** — "nível da água abaixo de X cm do sensor" = **distância medida** (`distance_cm < X`), único valor enviado.
- **A2** — Uma "coleta" no gráfico = 1 amostra (D2). Se preferir lotes, muda-se `chart_window`.
- **A3** — *(resolvido)* O `clear` agora roda apenas em falha de conexão (§0.1), conforme a intenção descrita.
- **A4** — *(aberto)* O formato ainda **não é JSON estrito** por causa da vírgula final (§0.2). O cliente tolera (D11); para JSON estrito, basta imprimir `","` só quando a amostra não for a última.

---

## 4. Arquitetura

```mermaid
flowchart LR
    ESP["ESP32<br/>servidor TCP :1024"]
    SIM["tools/sim_esp.py<br/>simulador e replay"]

    subgraph APP["Aplicação Python (PySide6, thread principal)"]
        UI["ui/main_window.py<br/>janela, painel, gráfico"]
        CLIENT["infra/tcp_client.py<br/>EspClient (QTcpSocket)"]
        PARSER["infra/parser.py<br/>FrameReader JSON"]
        COLLECTOR["services/collector.py<br/>orquestração"]
        HYDRO["domain/hydrology.py<br/>tendência e limiares"]
        REPO["infra/repository.py<br/>SQLite (sqlite3)"]
        DB[("data/monitor.db")]
    end

    ESP -->|"arrays JSON a cada 3 s"| CLIENT
    SIM -.->|"mesmo protocolo"| CLIENT
    CLIENT -->|"bytes"| PARSER
    PARSER -->|"lotes de distâncias"| COLLECTOR
    COLLECTOR --> REPO
    REPO --> DB
    COLLECTOR --> HYDRO
    HYDRO -->|"Evaluation"| COLLECTOR
    COLLECTOR -->|"sinais Qt"| UI
    UI -->|"conectar / aplicar parâmetros"| COLLECTOR
```

### 4.1 Camadas e responsabilidades

| Módulo | Responsabilidade | Depende de |
|--------|------------------|-----------|
| `domain/models.py` | `Sample`, `Batch`, `HydroParams`, `Evaluation`, `ConnectionStatus` | — |
| `domain/hydrology.py` | Regressão linear, taxa cm/min, classificação | `models` |
| `infra/parser.py` | `FrameReader`: delimitador `[...]`, sanitização de vírgula, `json.loads` | stdlib |
| `infra/tcp_client.py` | `QTcpSocket`, sessão, `seq`, `batch_seq`, timestamps, sinais | `parser`, `models` |
| `infra/repository.py` | Schema, migrações, CRUD, transações | `models` |
| `services/collector.py` | Liga cliente → repositório → avaliador → UI; reconexão | todos |
| `ui/*` | Widgets Qt, validação, gráfico, formatação | `services`, `domain` |
| `tools/sim_esp.py` | Servidor TCP de teste: cenários e **replay de arquivo JSON** | stdlib |
| `tests/*` | Testes unitários (`pytest`) | `domain`, `infra`, `tools` |

---

## 5. Estrutura de pastas

```
projeto_minihackaton/
├── plan/
│   ├── main.md                 # descrição original (não alterar)
│   └── plano.md                # este documento
├── embarcado/                  # intocável
├── src/
│   ├── __init__.py
│   └── monitor/
│       ├── __init__.py
│       ├── __main__.py         # permite: python -m src.monitor
│       ├── config.py
│       ├── domain/
│       │   ├── __init__.py
│       │   ├── models.py
│       │   └── hydrology.py
│       ├── infra/
│       │   ├── __init__.py
│       │   ├── parser.py
│       │   ├── tcp_client.py
│       │   └── repository.py
│       ├── services/
│       │   ├── __init__.py
│       │   └── collector.py
│       └── ui/
│           ├── __init__.py
│           ├── main_window.py
│           ├── connection_bar.py
│           ├── settings_panel.py
│           ├── state_card.py
│           └── history_chart.py
├── tools/
│   └── sim_esp.py
├── examples/
│   ├── enchente.json
│   ├── seca.json
│   └── normal.json
├── tests/
│   ├── test_parser.py
│   ├── test_hydrology.py
│   ├── test_repository.py
│   ├── test_timestamps.py
│   └── test_simulator.py
├── data/                       # criado em runtime; no .gitignore
├── requirements.txt
├── requirements-dev.txt
└── README.md
```

> `python -m src.monitor` é o comando oficial de execução (exige `src/__init__.py`).
> `config.py` lê `MONITOR_DB` (env) ou `--db` (CLI); padrão `data/monitor.db` relativo à raiz do projeto.

---

## 6. Protocolo de dados

### 6.1 Bytes enviados pelo firmware

Para cada ciclo de envio (`enviar_dados`, a cada 3000 ms):

```c
cliente.print("[\n");
while (pop(&fila, &d)) {
    cliente.print("{\n");
    cliente.print("  \"ultrassom\": ");
    cliente.print(d.ultrassom);
    cliente.print("\n},");
}
cliente.print("\n]");
cliente.println();
```

Exemplo com 2 amostras (`\n` explícito):

```text
[\n{\n  "ultrassom": 37\n},\n{\n  "ultrassom": 36\n},\n\n]\n
```

- **Vírgula final** após o último objeto → sanitizar antes de `json.loads` (D11).
- Fila vazia → `[\n\n]\n` → `[]` válido; deve ser aceito e **não** gerar amostras.
- Pode haver corte entre pacotes TCP em qualquer posição → framer com estado.
- Múltiplos arrays podem chegar no mesmo `readyRead`.
- O cliente **não deve enviar nada** (o firmware ignora leitura).

### 6.2 FrameReader

```python
class FrameReader:
    def feed(self, data: bytes) -> list[list[int]]: ...
```

Regras:

1. Acumula texto (UTF-8, `errors="replace"`) em buffer de até **64 KiB**.
2. Localiza `[` e percorre caracteres controlando **profundidade** e **contexto de string** (`"` + escape) — `[`/`]` dentro de string não contam.
3. Ao voltar a profundidade 0, tem um frame candidato:
   - `re.sub(r",\s*([\]}])", r"\1", frame)` (remove vírgula final);
   - `json.loads`; se falhar, registra `WARNING` e descarta **apenas** o frame;
   - valida `list[dict]` com `ultrassom` numérico (aceita `int`/`float`; ignora chaves futuras);
   - devolve a lista de distâncias na ordem do array.
4. Prefixo inválido antes de `[` é descartado; sufixo incompleto permanece no buffer.
5. Buffer estourado → limpa e emite aviso (não trava a UI).
6. `reset()` no disconnect: descarta frame parcial da sessão anterior.

### 6.3 Sessão e `seq`

- `Connection` é criada no sinal `connected`; `t0` = horário UTC do evento.
- `seq` é **global da sessão** (incrementa por amostra recebida), e `batch_seq` incrementa por array.
- `received_at_ms` = instante da chegada do array (mesmo para todas as amostras do lote).
- Reconexão → **nova** `connection`, `seq = 0`, `batch_seq = 0`; sem backlog (D5).

### 6.4 Timestamp (dois modos)

```text
modo index : t_i = t0 + seq_i × intervalo
modo batch : t_i = received_at_lote − (n − 1 − i) × intervalo
             e, entre lotes, t_i = max(t_i, t_última + 1 ms)   # monotonicidade
```

- `index` (padrão, D10) reproduz literalmente `plan/main.md` e, com o firmware atual (§0.1), é exato: as amostras são contínuas e o `seq` acompanha o intervalo de 500 ms.
- `batch` (alternativo) preserva o espaçamento interno do lote e reancora no relógio a cada 3 s; útil se houver perda de amostras (socket bloqueado) ou se o firmware voltar a descartar amostras.
- Aquecimento: nos primeiros 2 s de cada sessão os pontos aparecem no gráfico mas **não** publicam predição (cobre a corrida do primeiro lote, R11).
- A UI mostra um selo discreto "tempo inferido" e a barra de status mostra o desvio médio entre os dois modos (diagnóstico).
- A avaliação **só usa amostras da sessão corrente** (nunca uma janela que cruze reconexões).

---

## 7. Banco de dados (SQLite)

### 7.1 Diagrama entidade-relacionamento

```mermaid
erDiagram
    CONNECTION ||--o{ SAMPLE : "possui"
    CONNECTION ||--o{ PREDICTION : "gera"
    SAMPLE ||--o{ PREDICTION : "ultima amostra"

    CONNECTION {
        integer id PK
        text esp_ip
        integer port
        integer started_at_ms
        integer ended_at_ms
        text end_reason
        text time_mode
    }
    SAMPLE {
        integer id PK
        integer connection_id FK
        integer seq
        integer batch_seq
        integer sample_time_ms
        integer received_at_ms
        real distance_cm
        integer is_outlier
        text payload_json
    }
    PREDICTION {
        integer id PK
        integer connection_id FK
        integer last_sample_id FK
        integer evaluated_at_ms
        text state
        real rise_rate_cm_min
        real distance_cm
        integer window_samples
        text params_json
    }
    SETTINGS {
        text key PK
        text value
        integer updated_at_ms
    }
```

### 7.2 DDL de referência

```sql
PRAGMA journal_mode = WAL;
PRAGMA foreign_keys = ON;
PRAGMA synchronous = NORMAL;

CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS connection (
    id            INTEGER PRIMARY KEY,
    esp_ip        TEXT    NOT NULL,
    port          INTEGER NOT NULL,
    started_at_ms INTEGER NOT NULL,
    ended_at_ms   INTEGER,
    end_reason    TEXT,
    time_mode     TEXT    NOT NULL DEFAULT 'index'
                  CHECK (time_mode IN ('batch', 'index'))
);

CREATE TABLE IF NOT EXISTS sample (
    id              INTEGER PRIMARY KEY,
    connection_id   INTEGER NOT NULL REFERENCES connection(id) ON DELETE CASCADE,
    seq             INTEGER NOT NULL,
    batch_seq       INTEGER NOT NULL,
    sample_time_ms  INTEGER NOT NULL,
    received_at_ms  INTEGER NOT NULL,
    distance_cm     REAL    NOT NULL,
    is_outlier      INTEGER NOT NULL DEFAULT 0 CHECK (is_outlier IN (0, 1)),
    payload_json    TEXT    NOT NULL DEFAULT '{}',
    UNIQUE (connection_id, seq)
);

CREATE INDEX IF NOT EXISTS idx_sample_time ON sample (sample_time_ms);
CREATE INDEX IF NOT EXISTS idx_sample_conn ON sample (connection_id, id);
CREATE INDEX IF NOT EXISTS idx_sample_batch ON sample (connection_id, batch_seq);

CREATE TABLE IF NOT EXISTS prediction (
    id              INTEGER PRIMARY KEY,
    connection_id   INTEGER NOT NULL REFERENCES connection(id) ON DELETE CASCADE,
    last_sample_id  INTEGER NOT NULL REFERENCES sample(id) ON DELETE CASCADE,
    evaluated_at_ms INTEGER NOT NULL,
    state           TEXT    NOT NULL
                    CHECK (state IN ('enchente', 'seca', 'normal', 'indeterminado')),
    rise_rate_cm_min REAL   NOT NULL,
    distance_cm      REAL   NOT NULL,
    window_samples   INTEGER NOT NULL,
    params_json      TEXT   NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_prediction_conn ON prediction (connection_id, id);

CREATE TABLE IF NOT EXISTS settings (
    key           TEXT PRIMARY KEY,
    value         TEXT NOT NULL,
    updated_at_ms INTEGER NOT NULL
);
```

### 7.3 Políticas

- **Migrações** idempotentes (`schema_version` + `IF NOT EXISTS`), no start.
- **Inserção em lote** por transação única (`executemany` + `commit`).
- **Parâmetros**: `settings` key/value; padrões gravados na primeira execução (§9.1).
- **Predições**: linha nova apenas quando o estado muda (ou na primeira avaliação da sessão); `params_json` guarda snapshot de `HydroParams` + `time_mode`.
- **Retenção**: sem expurgo nesta versão.
- **Encerramento**: `ended_at_ms`/`end_reason` preenchidos em `closeEvent`; sessão sem `ended_at_ms` é tratada como "aberta".

---

## 8. Motor de avaliação (enchente/seca)

### 8.1 Convenção de sinal

O sensor mede a **distância até a água** em cm:

- distância **diminui** → água **sobe**;
- distância **aumenta** → água **desce**.

```text
slope_cm_s       = inclinação da reta (mínimos quadrados) de (t_seg, distance_cm)
rise_rate_cm_min = −slope_cm_s × 60        # positivo = subida, negativo = descida
```

Mínimos quadrados sobre a janela (robusto a um ponto isolado), não `(último − primeiro)`.

### 8.2 Regras (padrões de `plan/main.md`)

| Estado | Condição |
|--------|----------|
| `enchente` | `rise_rate_cm_min > flood_rise_cm_min` (6,0) **e** `distance_cm < flood_distance_cm` (12,0) |
| `seca` | `rise_rate_cm_min < −drought_fall_cm_min` (−2,0, descida > 2) **e** `distance_cm < drought_distance_cm` (20,0) |
| `normal` | janela válida e nenhuma condição acima |
| `indeterminado` | amostras válidas na janela `< min_samples` (padrão 4) ou sem dados recentes |

- `distance_cm` comparada é a da **amostra válida mais recente** da janela.
- `is_outlier = 1` nunca entra na regressão.
- Limiares **estritos** (`>` / `<`); valor no limiar não dispara (teste de borda).
- Janela: `sample_time >= última_amostra_valida.sample_time − eval_window_s`, **restrita à sessão corrente**.

### 8.3 Interface

```python
class PredictionState(StrEnum):
    FLOOD = "enchente"
    DROUGHT = "seca"
    NORMAL = "normal"
    UNKNOWN = "indeterminado"

@dataclass(frozen=True, slots=True)
class Evaluation:
    state: PredictionState
    rise_rate_cm_min: float      # + subida / − descida
    distance_cm: float
    window_start_ms: int
    window_end_ms: int
    window_samples: int
    reasons: tuple[str, ...]

def linear_slope_cm_per_min(points: Sequence[tuple[float, float]]) -> float: ...
def evaluate(samples: Sequence[Sample], params: HydroParams) -> Evaluation: ...
```

---

## 9. Parâmetros configuráveis

### 9.1 Painel na UI

Persistem em SQLite, botões **Aplicar** e **Restaurar padrões**; aplicação imediata (reavalia o buffer em memória).

| Chave | Rótulo na UI | Padrão | Faixa válida | Efeito |
|-------|--------------|--------|--------------|--------|
| `flood_rise_cm_min` | Subida p/ enchente (cm/min) | 6,0 | 0,1 – 1000 | limiar de taxa |
| `flood_distance_cm` | Distância p/ enchente (cm) | 12,0 | 0 – `max_distance_cm` | limiar de nível |
| `drought_fall_cm_min` | Descida p/ seca (cm/min) | 2,0 | 0,1 – 1000 | limiar de taxa |
| `drought_distance_cm` | Distância p/ seca (cm) | 20,0 | 0 – `max_distance_cm` | limiar de nível |
| `eval_window_s` | Janela de avaliação (s) | 10,0 | 1 – 120 | janela deslizante |
| `sample_interval_ms` | Intervalo de coleta (ms) | 500 | 50 – 5000 | inferência de tempo |
| `min_samples` | Amostras mínimas | 4 | 2 – 200 | valida a janela |
| `max_distance_cm` | Distância máxima válida (cm) | 0 (desativado) | 0 – 2000 | teto opcional de outlier |
| `chart_window` | Amostras no gráfico | 30 | 5 – 500 | histórico exibido |
| `esp_port` | Porta TCP | 1024 | 1 – 65535 | conexão |
| `timestamp_mode` | Modo de timestamp | `index` | `index` / `batch` | §6.4 |

Validação cruzada: `eval_window_s × 1000 / sample_interval_ms >= min_samples` (senão erro no formulário, sem gravar).

### 9.2 Constantes de execução (`config.py`, não persistidas)

- `CONNECT_TIMEOUT_MS = 3000`
- `RECONNECT_INTERVAL_MS = 3000`
- `RECONNECT_MAX_ATTEMPTS = 0` (0 = infinito)
- `FLUSH_PERIOD_MS = 3000` (diagnóstico e limite do aviso de drift)
- `IDLE_WARNING_MS = 10000` (conectado sem dados → aviso na barra)
- `MAX_FRAME_BUFFER = 65536`

---

## 10. Fluxo principal

```mermaid
sequenceDiagram
    autonumber
    actor U as Usuario
    participant W as MainWindow
    participant C as Collector
    participant R as Repository
    participant T as EspClient
    participant P as FrameReader
    participant H as hydrology

    U->>W: informa IP e porta e clica Conectar
    W->>C: connect(ip, porta)
    C->>R: start_connection(ip, porta, agora, time_mode)
    R-->>C: connection_id
    C->>T: connectToHost(ip, porta)
    T-->>C: sinal connected
    Note over T: t0 = agora, seq = 0 e batch_seq = 0

    loop a cada ~3 s
        T-->>C: readyRead(bytes)
        C->>P: feed(bytes)
        P-->>C: um ou mais lotes de distancias
        C->>C: timestamps do lote e monotonicidade
        C->>R: insert_batch(lote)
        C->>H: evaluate(janela da sessao atual)
        H-->>C: Evaluation
        C-->>W: amostras_recebidas e estado_atualizado
        W->>W: atualiza grafico e cartao de estado
    end

    U->>W: clica Desconectar
    W->>C: disconnect()
    C->>R: finish_connection(id, agora, motivo)
    C->>T: disconnectFromHost
```

### 10.1 Máquina de estados da previsão

```mermaid
stateDiagram-v2
    [*] --> Indeterminado
    Indeterminado --> Normal: janela valida sem limiar
    Normal --> Enchente: subida acima do limiar e nivel abaixo do limite
    Normal --> Seca: descida acima do limiar e nivel abaixo do limite
    Enchente --> Normal: subida deixa de superar o limiar
    Seca --> Normal: descida deixa de superar o limiar
    Enchente --> Indeterminado: dados insuficientes
    Seca --> Indeterminado: dados insuficientes
    Enchente --> Seca: inversao da tendencia
    Seca --> Enchente: inversao da tendencia
```

---

## 11. Interface gráfica

### 11.1 Layout

```text
┌──────────────────────────────────────────────────────────────────────────────┐
│ [IP do ESP: 192.168.0.10] [Porta: 1024] [ Conectar ]   ● Conectado  25,3 s   │
├───────────────────────────┬──────────────────────────────────────────────────┤
│ CONEXÃO                   │  Últimas 30 coletas (15 s nominais)              │
│  IP ....................  │                                                  │
│  Porta .................  │      │                                           │
│  [ Desconectar ]          │   cm │      ╭─╮                                │
│                           │      │  ╭───╯ ╰──╮                             │
│ ESTADO ATUAL              │      │──╯        ╰──                           │
│  ┌─────────────────────┐  │      └───────────────────── tempo (hh:mm:ss)    │
│  │     ENCHENTE        │  │                                                  │
│  │  subida 192,0 cm/min│  │  [ ] Inverter eixo (nível cresce p/ cima)        │
│  │  distância 8,0 cm   │  │  [x] Tempo inferido (modo index)                 │
│  └─────────────────────┘  │                                                  │
│                           │                                                  │
│ PARÂMETROS                │                                                  │
│  Subida p/ enchente  [6]  │                                                  │
│  Distância p/ ench. [12]  │                                                  │
│  Descida p/ seca     [2]  │                                                  │
│  Distância p/ seca  [20]  │                                                  │
│  Janela (s)         [10]  │                                                  │
│  Timestamp  [index ▾]     │                                                  │
│  [ Aplicar ] [Padrões]    │                                                  │
├───────────────────────────┴──────────────────────────────────────────────────┤
│ Sessão 7 · 42 amostras · 9 lotes · última coleta há 1,5 s · data/monitor.db  │
└──────────────────────────────────────────────────────────────────────────────┘
```

### 11.2 Componentes

| Widget | Conteúdo / comportamento |
|--------|--------------------------|
| `connection_bar.py` | `QLineEdit` de IP (validação IPv4; hostname opcional), `QSpinBox` de porta, botão Conectar/Desconectar, indicador colorido + status, "última coleta há X s" (timer 500 ms). |
| `settings_panel.py` | Spin boxes de §9.1, `QComboBox` de `timestamp_mode`, Aplicar (só com formulário válido), Restaurar padrões com confirmação. |
| `state_card.py` | Cartão grande do estado (vermelho=enchente, laranja=seca, verde=normal, cinza=indeterminado), taxa (cm/min com sinal), distância atual e nota "previsão de tendência". |
| `history_chart.py` | `QChartView` (`QLineSeries` + `QDateTimeAxis` + `QValueAxis`), limite = `chart_window`, eixo Y "distância (cm) — menor = água mais alta", inversão opcional, sem animação. |
| `main_window.py` | Layout, conexões de sinais, `QStatusBar` (sessão, amostras, lotes, banco), `closeEvent` finaliza sessão. |

### 11.3 Regras de UI

- Sem conexão: parâmetros habilitados; gráfico mostra as últimas 30 amostras do banco; cartão "INDETERMINADO". Ao conectar, o gráfico é limpo e passa a exibir apenas a sessão corrente.
- IP inválido/vazio → botão Conectar desabilitado (tooltip explica).
- Falha ao conectar → mensagem inline, status `Erro`, permite nova tentativa.
- Reconexão → status `Reconectando`; sucesso → nova sessão (`seq`/`batch_seq` zerados).
- Conectado sem dados por > 10 s → aviso "conectado, sem dados".
- Nunca bloquear a UI; conexão com `CONNECT_TIMEOUT_MS`.

---

## 12. Simulador do ESP (`tools/sim_esp.py`)

### 12.1 Cenários sintéticos

`--scenario normal|enchente|seca|ruido|parado` + `--rate` + `--seed` (reprodutibilidade).

### 12.2 Replay de lista JSON (requisito novo)

- `--values-file CAMINHO` (alias `--file`): cada item da lista é **uma amostra** (distância em cm), consumida a cada `--interval` (padrão 500 ms) e enviada no lote a cada `--flush` (padrão 3000 ms), com o **mesmo enquadramento do firmware**.
- Formato aceito:

```json
[40.0, 38.4, 36.8, 35.2, 33.6, 32.0]
```

  ou, com metadados:

```json
{
  "values": [40.0, 38.4, 36.8],
  "interval_ms": 500,
  "flush_ms": 3000,
  "on_end": "hold"
}
```

- Flags de CLI **sobrescrevem** os metadados do arquivo.
- Validação: raiz precisa ser lista ou objeto com `values`; cada item deve ser número finito; lista vazia → erro com código de saída 2. Aviso (não erro) para valores fora de 0–450 cm.
- Fim da lista: `--on-end hold` (repete o último valor; **padrão**), `loop` (recomeça) ou `stop` (envia o último lote e encerra a conexão).
- `--compat firmware|strict`: `firmware` (padrão) emite a **vírgula final** como o ESP; `strict` emite JSON válido (para testar tolerância e robustez futura).
- Arquivos de exemplo em `examples/` (enchente, seca, normal), gerados com 21 amostras para cobrir 10 s.
- Log em stdout: lote, quantidade, primeiro/último valor, total consumido.

```bash
# terminal 1 — replay
python tools/sim_esp.py --values-file examples/enchente.json
# terminal 1 — cenário
python tools/sim_esp.py --scenario seca --rate 3
# terminal 2
python -m src.monitor          # IP 127.0.0.1, porta 1024
```

Exemplo de `examples/enchente.json` (40 → 8 cm em 10 s):

```json
[40.0, 38.4, 36.8, 35.2, 33.6, 32.0, 30.4, 28.8, 27.2, 25.6,
 24.0, 22.4, 20.8, 19.2, 17.6, 16.0, 14.4, 12.8, 11.2, 9.6, 8.0]
```

---

## 13. Testes

### 13.1 Unitários (`pytest`)

| Arquivo | Casos mínimos |
|---------|---------------|
| `test_parser.py` | array de 1 e de N objetos; **vírgula final**; lote vazio `[]`; array partido em 2 e em 3 leituras (byte a byte); dois arrays num único `feed`; lixo antes do `[`; `[` dentro de string não confunde o framer; frame truncado fica no buffer e é descartado no `reset()`; JSON malformado é ignorado sem exceção; buffer estourado limpa. |
| `test_timestamps.py` | modo `index`: `t0 + seq×500`; modo `batch`: último do lote ancorado em `received_at`, espaçamento interno correto; monotonicidade entre lotes; lote de 1 amostra; intervalo configurável (250 ms); batimento com `CLOCK` simulado. |
| `test_hydrology.py` | regressão exata em reta; subida rápida e perto → `enchente`; descida rápida e perto → `seca`; rápido e longe → `normal`; valores exatamente no limiar → `normal`; `outlier` ignorado; janela descarta antigas; janela nunca cruza sessão; `< min_samples` → `indeterminado`. |
| `test_repository.py` | migração idempotente (2×); `UNIQUE(connection_id, seq)`; `last_samples(30)` cronológico; parâmetros round-trip; snapshot `params_json`; `batch_seq` e `time_mode` persistidos; `finish_connection`. |
| `test_simulator.py` | geração de frames `firmware` contém vírgula final e `strict` não; `hold/loop/stop` consomem a lista corretamente; arquivo inválido → erro claro; replay produz exatamente os valores do arquivo na ordem. |

### 13.2 Critérios de aceitação (verificáveis)

| ID | Critério | Como verificar |
|----|----------|----------------|
| AC-01 | App abre em < 3 s, status "Desconectado", banco criado em `data/monitor.db`. | executar `python -m src.monitor`; `sqlite3 data/monitor.db .tables`. |
| AC-02 | IP inválido desabilita "Conectar". | digitar `999.1.1.1` e vazio. |
| AC-03 | Conecta ao simulador em < 2 s e grava 1 linha em `connection` com `time_mode`. | status "Conectado"; `SELECT * FROM connection;`. |
| AC-04 | Cada array gera N linhas em `sample` com `seq` contíguo, `batch_seq` crescente e `sample_time_ms` estritamente crescente (Δ = intervalo dentro do lote). | consulta ordenada por `id`. |
| AC-05 | Gráfico mostra no máximo 30 pontos, X em horário local, Y em cm. | contar pontos; ler eixos. |
| AC-06 | Replay `examples/enchente.json` → cartão ENCHENTE em ≤ 15 s e linha em `prediction`. | simulador + consulta. |
| AC-07 | Replay `examples/seca.json` → cartão SECA em ≤ 15 s. | idem. |
| AC-08 | Mudar `flood_rise_cm_min` para 500 ⇒ mesma série deixa de indicar enchente imediatamente. | aplicar e observar. |
| AC-09 | Parâmetros persistem após fechar/reabrir. | alterar, fechar, abrir, conferir. |
| AC-10 | Desconectar preenche `ended_at_ms`; reconectar cria novo `connection_id` com `seq`/`batch_seq` em 0. | consultas SQL. |
| AC-11 | `pytest` verde (parser, timestamps, hydrology, repository, simulator). | `pytest -q`. |
| AC-12 | Matar o simulador → "Reconectando"; reiniciar → reconecta sem reiniciar o app. | matar/religar `sim_esp.py`. |
| AC-13 | Replay de lista de 100 valores → exatamente 100 linhas em `sample`, na ordem do arquivo. | `SELECT count(*), min(distance_cm), max(distance_cm) FROM sample WHERE connection_id = ...;`. |
| AC-14 | Frame com vírgula final é aceito; `strict` e `firmware` produzem os mesmos valores no cliente. | rodar com `--compat` alternado. |
| AC-15 | Modo `index` (padrão) e `batch` geram timestamps monotônicos; com o firmware corrigido, o desvio entre eles fica ≤ 3 s. | barra de status + `SELECT sample_time_ms ...`. |

> AC-12 depende do ESP real permitir nova conexão; com o simulador é garantido.

### 13.3 Cenários numéricos (dados sintéticos)

| Cenário | Distância | Taxa calculada | Distância final | Esperado |
|---------|-----------|----------------|-----------------|----------|
| Enchente | 40 → 8 cm em 10 s | +192 cm/min | 8 cm | `enchente` (192 > 6 e 8 < 12) |
| Seca | 5 → 18 cm em 10 s | −78 cm/min | 18 cm | `seca` (descida 78 > 2 e 18 < 20) |
| Subida longe | 60 → 28 cm em 10 s | +192 cm/min | 28 cm | `normal` (28 > 12) |
| Descida longe | 60 → 30 cm em 10 s | −180 cm/min | 30 cm | `normal` (30 > 20) |
| Ruído | ±0,5 cm | ≈ 0 | ~40 cm | `normal` |
| Dados insuficientes | 3 pontos | — | — | `indeterminado` |

---

## 14. Verificação manual (container "programando")

Este agente de planejamento **não compila nem executa** o projeto. No container de programação:

```bash
python -V                                    # confirme versão com wheel de PySide6 (ver R12)
python -m venv .venv
. .venv/bin/activate
pip install -r requirements.txt -r requirements-dev.txt
pytest -q                                    # esperado: tudo passando
python tools/sim_esp.py --values-file examples/enchente.json   # terminal 1
python -m src.monitor                        # terminal 2
```

Esperado: lotes a cada ~3 s, gráfico preenchendo, cartão mudando para **ENCHENTE** em ~10–15 s, linhas em `sample`/`prediction`; trocar `flood_rise_cm_min` para 500 → volta a **NORMAL** sem reconectar.

Com ESP real: ler o IP no `Serial Monitor` (`IP: 192.168.x.y`), informar na UI e conectar. O ESP só inicia a amostragem após o primeiro cliente, então `t0` ≈ início da série.

---

## 15. Riscos e limitações

| ID | Risco | Impacto | Mitigação |
|----|-------|---------|-----------|
| R1 | Lote pode chegar atrasado (envio a cada 3 s). | Timestamp difere do real em até ~3 s. | `received_at_ms` gravado; modo `batch` disponível; desvio exibido. |
| R2 | *(resolvido na v0.3)* `clear` agora condicional a `conexao_perdida` (§0.1). | — | Modo `batch` mantido como alternativa para perda de amostras. |
| R3 | Vírgula final no array (não é JSON estrito). | `json.loads` falha. | Sanitização D11 + teste; simulador `--compat firmware` reproduz o caso. |
| R4 | `Ultrasonic` devolve 0 em timeout (o timeout de 500 ms permite leituras de até ~8 m). | Falso positivo ou descarte de leitura válida. | Descarta sempre `<= 0`; teto opcional `max_distance_cm` (padrão desligado). |
| R5 | Firmware só envia `ultrassom`. | Requisito futuro não coberto. | Parser extensível + `payload_json`; migração futura. |
| R6 | Parser precisa lidar com frame partido em qualquer byte. | Perda de lote. | Framer com profundidade/estado + `reset()` no disconnect + testes byte a byte. |
| R7 | Porta 1024 pode ser bloqueada por firewall/rede. | Falha de conexão. | Status de erro com `QTcpSocket.errorString()`, timeout curto. |
| R8 | SQLite + gráfico no thread principal. | UI engasga em rajadas grandes. | 2 amostras/s é trivial; inserção em lote; sem animação. |
| R9 | PySide6/QtCharts ausente. | App não inicia. | `requirements.txt` fixa `PySide6>=6.7,<7`; erro amigável se o import falhar. |
| R10 | Reconexão real pode reutilizar `cliente` antigo no ESP. | Não reconecta sem reboot. | Backoff + status claro; documentar no README. |
| R12 | PySide6 pode não ter wheel para Python 3.14. | `pip install` falha. | Conferir a versão do Python no container "programando"; fixar `PySide6` compatível ou usar venv 3.12/3.13; QtCharts vem no meta-pacote `PySide6`. |
| R11 | Corrida na reconexão: o primeiro lote pode conter amostras antigas drenadas antes do `clear`. | Um lote inicial com valores defasados. | Aquecimento de 2 s sem publicar predição; janela de 10 s dilui; `index`/`batch` monotônicos. |

---

## 16. Ordem de implementação

1. **P1 — Esqueleto**: requirements, pacote `src/monitor`, `config.py`, janela abrindo.
2. **P2 — Banco**: `repository.py` + migrações + testes.
3. **P3 — Parser e cliente**: `parser.py` (array/vírgula final/fragmentação), `tcp_client.py`, `test_parser.py`, `test_timestamps.py`.
4. **P4 — Avaliação**: `hydrology.py` + testes.
5. **P5 — Orquestração**: `collector.py` (sessão, lotes, reconexão, predições).
6. **P6 — UI**: barra, parâmetros (incl. `timestamp_mode`), cartão, gráfico, statusbar.
7. **P7 — Simulador**: cenários + `--values-file` + `examples/` + `test_simulator.py`.
8. **P8 — Validação**: rodar ACs, README e histórico deste plano.

---

## 17. Histórico do documento

| Versão | Data | Mudança |
|--------|------|---------|
| 0.1 | 2026-12-03 | Criação a partir de `plan/main.md` e leitura do firmware. |
| 0.2 | 2026-12-03 | Firmware revisado: lote agora é **array JSON** (com vírgula final) e fila é limpa na reconexão. Adicionados D4/D5/D10–D13, modo de timestamp `batch`/`index`, colunas `batch_seq` e `time_mode`, framer de arrays, riscos R2/R3/R6/R10, AC-13–AC-15 e replay de lista JSON no simulador (`--values-file`, `--on-end`, `--compat`, `examples/`). |
| 0.3 | 2026-12-03 | `clear` corrigido no firmware com flag `conexao_perdida` → timestamps contínuos, `index` promovido a padrão (D10) e R2 encerrado. Vírgula final **continua** (§0.2, A4); sanitização D11 mantida. Adicionados aquecimento de 2 s e R11 (corrida do primeiro lote). |
| 0.4 | 2026-12-03 | Endurecimento: `max_distance_cm` desativado por padrão e apenas `<= 0` invalidado (D9), gráfico reiniciado ao conectar (D12) e risco R12 (PySide6 × Python 3.14). Vírgula final segue pendente (A4). |
