DROP DATABASE IF EXISTS coffee_shop;
CREATE DATABASE coffee_shop;
USE coffee_shop;

CREATE TABLE Customer (
    customer_id INT PRIMARY KEY AUTO_INCREMENT,
    first_name  VARCHAR(20) NOT NULL,
    last_name   VARCHAR(20) NOT NULL
);

CREATE TABLE Employee (
    employee_id  INT PRIMARY KEY AUTO_INCREMENT,
    first_name   VARCHAR(20) NOT NULL,
    last_name    VARCHAR(20) NOT NULL,
    job_position VARCHAR(20) NOT NULL
);

CREATE TABLE Category (
    category_id   INT PRIMARY KEY AUTO_INCREMENT,
    category_name VARCHAR(100) NOT NULL UNIQUE
);

CREATE TABLE CustomerPhone (
    customer_id  INT NOT NULL,
    phone_number VARCHAR(20) NOT NULL,
    PRIMARY KEY (customer_id, phone_number),
    FOREIGN KEY (customer_id) REFERENCES Customer(customer_id)
                ON DELETE CASCADE    -- if a customer is deleted, their phone numbers should probably be deleted too
);

CREATE TABLE Product (
    product_id    INT PRIMARY KEY AUTO_INCREMENT,
    category_id   INT NOT NULL,
    product_name  VARCHAR(100) NOT NULL,
    description   VARCHAR(250),
    current_price DECIMAL(6,2) NOT NULL CHECK (current_price >= 0),
    FOREIGN KEY (category_id) REFERENCES Category(category_id)
                ON DELETE RESTRICT -- a product must always keep a category
);

CREATE TABLE Orders (
    order_id       INT PRIMARY KEY AUTO_INCREMENT,
    customer_id    INT NOT NULL,
    employee_id    INT NOT NULL,
    order_datetime DATETIME NOT NULL,
    order_status   VARCHAR(20) NOT NULL,
    FOREIGN KEY (customer_id) REFERENCES Customer(customer_id)
                ON DELETE RESTRICT, -- past orders must be kept (interview Q8)
    FOREIGN KEY (employee_id) REFERENCES Employee(employee_id)
                ON DELETE RESTRICT  -- every order needs an employee, so it cannot become NULL
);

CREATE TABLE OrderItem (
    order_id   INT NOT NULL,
    product_id INT NOT NULL,
    quantity   INT NOT NULL CHECK (quantity > 0),
    unit_price DECIMAL(6,2) NOT NULL CHECK (unit_price >= 0),
    PRIMARY KEY (order_id, product_id),
    FOREIGN KEY (order_id) REFERENCES Orders(order_id)
                ON DELETE CASCADE, -- line items only exist as part of their order
    FOREIGN KEY (product_id) REFERENCES Product(product_id)
                ON DELETE RESTRICT -- do not delete a product that appears in past sales
);