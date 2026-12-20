-- Dados ficticios para ambiente local/analitico do NL2SQL Agent (DuckDB).
-- As colunas email, cpf e telefone em customers existem propositalmente
-- para validar o bloqueio de dados sensiveis pelos guardrails de AST.

CREATE TABLE customers (
    customer_id INTEGER PRIMARY KEY,
    full_name VARCHAR NOT NULL,
    email VARCHAR NOT NULL,
    cpf VARCHAR NOT NULL,
    telefone VARCHAR NOT NULL,
    city VARCHAR NOT NULL,
    state VARCHAR(2) NOT NULL,
    segment VARCHAR NOT NULL,
    created_at DATE NOT NULL
);

CREATE TABLE products (
    product_id INTEGER PRIMARY KEY,
    sku VARCHAR NOT NULL,
    product_name VARCHAR NOT NULL,
    category VARCHAR NOT NULL,
    unit_price DECIMAL(10, 2) NOT NULL,
    cost_price DECIMAL(10, 2) NOT NULL,
    active BOOLEAN NOT NULL
);

CREATE TABLE orders (
    order_id INTEGER PRIMARY KEY,
    customer_id INTEGER NOT NULL REFERENCES customers(customer_id),
    order_date DATE NOT NULL,
    status VARCHAR NOT NULL,
    sales_channel VARCHAR NOT NULL,
    shipping_fee DECIMAL(10, 2) NOT NULL,
    total_amount DECIMAL(10, 2) NOT NULL
);

CREATE TABLE order_items (
    order_item_id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders(order_id),
    product_id INTEGER NOT NULL REFERENCES products(product_id),
    quantity INTEGER NOT NULL,
    unit_price DECIMAL(10, 2) NOT NULL,
    discount_amount DECIMAL(10, 2) NOT NULL
);

CREATE TABLE payments (
    payment_id INTEGER PRIMARY KEY,
    order_id INTEGER NOT NULL REFERENCES orders(order_id),
    payment_method VARCHAR NOT NULL,
    payment_status VARCHAR NOT NULL,
    paid_amount DECIMAL(10, 2) NOT NULL,
    paid_at TIMESTAMP
);

INSERT INTO customers VALUES
    (1, 'Ana Souza', 'ana.souza@example.test', '111.222.333-01', '+55 11 90000-0001', 'Sao Paulo', 'SP', 'enterprise', '2025-01-10'),
    (2, 'Bruno Lima', 'bruno.lima@example.test', '111.222.333-02', '+55 21 90000-0002', 'Rio de Janeiro', 'RJ', 'smb', '2025-01-18'),
    (3, 'Carla Mendes', 'carla.mendes@example.test', '111.222.333-03', '+55 31 90000-0003', 'Belo Horizonte', 'MG', 'consumer', '2025-02-02'),
    (4, 'Diego Rocha', 'diego.rocha@example.test', '111.222.333-04', '+55 41 90000-0004', 'Curitiba', 'PR', 'enterprise', '2025-02-14'),
    (5, 'Eduarda Alves', 'eduarda.alves@example.test', '111.222.333-05', '+55 51 90000-0005', 'Porto Alegre', 'RS', 'smb', '2025-03-01'),
    (6, 'Felipe Costa', 'felipe.costa@example.test', '111.222.333-06', '+55 11 90000-0006', 'Campinas', 'SP', 'consumer', '2025-03-19'),
    (7, 'Gabriela Dias', 'gabriela.dias@example.test', '111.222.333-07', '+55 71 90000-0007', 'Salvador', 'BA', 'smb', '2025-04-05'),
    (8, 'Henrique Martins', 'henrique.martins@example.test', '111.222.333-08', '+55 81 90000-0008', 'Recife', 'PE', 'enterprise', '2025-04-22'),
    (9, 'Isabela Ferreira', 'isabela.ferreira@example.test', '111.222.333-09', '+55 61 90000-0009', 'Brasilia', 'DF', 'consumer', '2025-05-09'),
    (10, 'Joao Oliveira', 'joao.oliveira@example.test', '111.222.333-10', '+55 48 90000-0010', 'Florianopolis', 'SC', 'smb', '2025-05-27');

INSERT INTO products VALUES
    (101, 'SKU-NOTE-01', 'Notebook Pro 14', 'eletronicos', 6500.00, 4800.00, TRUE),
    (102, 'SKU-MON-02', 'Monitor 27 4K', 'eletronicos', 2200.00, 1500.00, TRUE),
    (103, 'SKU-TECL-03', 'Teclado Mecanico', 'perifericos', 450.00, 260.00, TRUE),
    (104, 'SKU-MOUS-04', 'Mouse Sem Fio', 'perifericos', 220.00, 110.00, TRUE),
    (105, 'SKU-CAD-05', 'Cadeira Ergonomica', 'moveis', 1800.00, 1150.00, TRUE),
    (106, 'SKU-MESA-06', 'Mesa Regulavel', 'moveis', 2400.00, 1600.00, TRUE),
    (107, 'SKU-HEAD-07', 'Headset Noise Cancel', 'acessorios', 890.00, 520.00, TRUE),
    (108, 'SKU-WEBC-08', 'Webcam Full HD', 'acessorios', 380.00, 210.00, FALSE);

INSERT INTO orders VALUES
    (1001, 1, '2026-01-12', 'paid', 'web', 45.00, 8745.00),
    (1002, 2, '2026-01-18', 'paid', 'sales', 30.00, 2230.00),
    (1003, 3, '2026-01-25', 'cancelled', 'app', 20.00, 470.00),
    (1004, 4, '2026-02-04', 'paid', 'sales', 60.00, 13060.00),
    (1005, 5, '2026-02-14', 'paid', 'web', 50.00, 4250.00),
    (1006, 6, '2026-02-20', 'pending', 'app', 15.00, 685.00),
    (1007, 7, '2026-03-03', 'paid', 'web', 40.00, 2680.00),
    (1008, 8, '2026-03-11', 'paid', 'sales', 80.00, 11180.00),
    (1009, 9, '2026-03-19', 'paid', 'app', 25.00, 1135.00),
    (1010, 10, '2026-04-02', 'paid', 'web', 35.00, 4435.00),
    (1011, 1, '2026-04-15', 'paid', 'sales', 55.00, 4755.00),
    (1012, 4, '2026-04-28', 'refunded', 'web', 45.00, 2245.00);

INSERT INTO order_items VALUES
    (1, 1001, 101, 1, 6500.00, 0.00),
    (2, 1001, 102, 1, 2200.00, 0.00),
    (3, 1002, 102, 1, 2200.00, 0.00),
    (4, 1003, 103, 1, 450.00, 0.00),
    (5, 1004, 101, 2, 6500.00, 0.00),
    (6, 1005, 105, 1, 1800.00, 0.00),
    (7, 1005, 106, 1, 2400.00, 0.00),
    (8, 1006, 103, 1, 450.00, 0.00),
    (9, 1006, 104, 1, 220.00, 0.00),
    (10, 1007, 105, 1, 1800.00, 50.00),
    (11, 1007, 107, 1, 890.00, 0.00),
    (12, 1008, 101, 1, 6500.00, 0.00),
    (13, 1008, 102, 2, 2200.00, 0.00),
    (14, 1008, 104, 1, 220.00, 20.00),
    (15, 1009, 107, 1, 890.00, 0.00),
    (16, 1009, 104, 1, 220.00, 0.00),
    (17, 1010, 102, 2, 2200.00, 0.00),
    (18, 1011, 106, 1, 2400.00, 0.00),
    (19, 1011, 105, 1, 1800.00, 0.00),
    (20, 1011, 103, 1, 450.00, 0.00),
    (21, 1011, 108, 1, 380.00, 330.00),
    (22, 1012, 102, 1, 2200.00, 0.00);

INSERT INTO payments VALUES
    (5001, 1001, 'credit_card', 'approved', 8745.00, TIMESTAMP '2026-01-12 10:15:00'),
    (5002, 1002, 'pix', 'approved', 2230.00, TIMESTAMP '2026-01-18 14:22:00'),
    (5003, 1003, 'boleto', 'cancelled', 470.00, NULL),
    (5004, 1004, 'credit_card', 'approved', 13060.00, TIMESTAMP '2026-02-04 09:05:00'),
    (5005, 1005, 'pix', 'approved', 4250.00, TIMESTAMP '2026-02-14 16:40:00'),
    (5006, 1006, 'boleto', 'pending', 685.00, NULL),
    (5007, 1007, 'pix', 'approved', 2680.00, TIMESTAMP '2026-03-03 11:30:00'),
    (5008, 1008, 'credit_card', 'approved', 11180.00, TIMESTAMP '2026-03-11 15:10:00'),
    (5009, 1009, 'pix', 'approved', 1135.00, TIMESTAMP '2026-03-19 19:55:00'),
    (5010, 1010, 'boleto', 'approved', 4435.00, TIMESTAMP '2026-04-03 08:20:00'),
    (5011, 1011, 'credit_card', 'approved', 4755.00, TIMESTAMP '2026-04-15 13:45:00'),
    (5012, 1012, 'credit_card', 'refunded', 2245.00, TIMESTAMP '2026-04-28 17:05:00');
