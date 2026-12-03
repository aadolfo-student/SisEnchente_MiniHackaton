Este é um projeto que visa monitorar dados recebidos de um sensor ultrassônico para prever enchentes ou secas. A pasta @embarcados possui o código do microcontrolador **ESP32 WROOM DA**, código esse que **NÃO DEVE SER ALTERADO SOB NENHUMA HIPÓTESE**. Os dados coletados, aliás, podem não vir apenas do sensor ultrassônico, como também de outros sensores, como temperatura, umidade e de uma bóia.

De forma geral, os dados serão enviados via TCP para um computador cliente, reponsável por recebe-los, guarda-los e processa-los. Como por hora, isso é apenas um protótipo, os parâmetros do sistema serão:

- Caso a velocidade de subida da água seja superior a 6 cm/min, e o nível da água lido pelo sensor estiver a menos de 12 cm, o sistema entende com enchente.
- Se por outro lado, a velocidade de descida da água for superior a 2 cm/min, com o nível da água abaixo de 20 cm do sensor, o sistema entende como seca.

Lembrando que em ambos os casos o sistema da sua previsão, não significa que já estamos em enchente ou seca.

Além disso, o sistema também será responsável por persistir esses dados em algum lugar, e mostrar o histórico de dados recebidos em um gráfico. Como o ESP não registra o momento em que o dado foi coletado, o sistema deve inferir isso, tendo em mãos o momento que a conexão foi estabelecida, e sabendo que a partir desse momento, o ESP coletou os dados a cada 500 ms. A patir dos dados coletados nos últimos 10 segundos, o sistema deve realizar as avaliações descritas anteriormente.

Os parâmetros passados aqui para verificar se é uma enchente ou seca são meramente ilustrativos, e deve ser possível ajustá-los na aplicação.