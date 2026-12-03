// fila_dados.ino
#ifndef FILA_DADOS_H
#define FILA_DADOS_H

#ifndef FILA_LENGTH
#define FILA_LENGTH 16
#endif

typedef struct Dado {
    uint ultrassom;
} Dado;

typedef struct {
    Dado itens[FILA_LENGTH];
    unsigned int inicio; // índice do primeiro elemento
    unsigned int fim;    // índice do próximo slot livre
    unsigned int count;  // quantidade atual (facilita distinguir cheia/vazia)
} FilaDados;

// Inicializa a fila
static inline void fila_init(FilaDados *fila) {
    fila->inicio = 0;
    fila->fim = 0;
    fila->count = 0;
}

// Verifica se está vazia
static inline int is_empty(const FilaDados *fila) {
    return fila->count == 0;
}

// Verifica se está cheia
static inline int is_full(const FilaDados *fila) {
    return fila->count == FILA_LENGTH;
}

// Insere um Dado no final. Retorna 1 em sucesso, 0 se cheia.
static inline int push(FilaDados *fila, const Dado *dado) {
    if (dado == 0 || is_full(fila)) return 0;

    fila->itens[fila->fim] = *dado;
    fila->fim = (fila->fim + 1) % FILA_LENGTH;
    fila->count++;
    return 1;
}

// Remove o Dado do início. Retorna 1 em sucesso, 0 se vazia.
// O dado removido é copiado para *saida (se saida != 0).
static inline int pop(FilaDados *fila, Dado *saida) {
    if (is_empty(fila)) return 0;

    if (saida != 0) {
        *saida = fila->itens[fila->inicio];
    }
    fila->inicio = (fila->inicio + 1) % FILA_LENGTH;
    fila->count--;
    return 1;
}

// Limpa a fila
static inline void clear(FilaDados *fila) {
    fila->inicio = 0;
    fila->fim = 0;
    fila->count = 0;
}

#endif // FILA_DADOS_H