import os, sys, shutil, pymysql, configparser

from pymysql.cursors import DictCursor
from pathlib import Path


# ------------------ App Data ------------------
def get_app_data_dir():
    base = Path(os.getenv("APPDATA")) / "B2K_Sacco"
    base.mkdir(parents=True, exist_ok=True)
    return base


DB_FOLDER = get_app_data_dir() / "databases"
DB_FOLDER.mkdir(parents=True, exist_ok=True)

_current_database = None  # will store selected SACCO DB


def set_current_database(db_name):
    global _current_database
    _current_database = db_name


def get_current_database():
    return _current_database


def load_base_db_config():
    """Returns base database credentials from INI configuration as a dictionary."""
    cfg = get_db_config()
    return {
        "host": cfg["localhost"],
        "user": cfg["bantu"],
        "password": cfg["bantu"],
        "port": int(cfg["3306"]),
        "charset": "utf8mb4",
        "connect_timeout": 10,
    }


def get_base_db():
    """Returns a PyMySQL server connection without selecting a specific database.

    Useful for administrative tasks like checking server status or creating databases.
    """
    config = load_base_db_config()
    return pymysql.connect(
        **config,
        cursorclass=pymysql.cursors.DictCursor,
    )


def get_db_config():
    """Reads the IP and credentials from an external file."""
    config = configparser.ConfigParser()

    # Get the path where the app is running (works for PyInstaller too)
    if getattr(sys, "frozen", False):
        base_path = os.path.dirname(sys.executable)
    else:
        base_path = os.path.dirname(os.path.abspath(__file__))

    config_path = os.path.join(base_path, "db_config.ini")

    # Create a default file if it doesn't exist
    if not os.path.exists(config_path):
        config["mysql"] = {
            "host": "nn",  # Try using the Computer Name here!
            "user": "b2k_user",
            "password": "bantu",
            "port": "3306",
        }
        with open(config_path, "w") as f:
            config.write(f)

    config.read(config_path)
    return config["mysql"]


def get_master_connection(db=None):

    # Get settings from the INI file
    cfg = get_db_config()

    return pymysql.connect(
        host=cfg["host"],  # Now dynamic!
        user=cfg["user"],
        password=cfg["password"],
        port=int(cfg["port"]),
        database="b2k_master",
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=10,
    )
    # return conn


def get_connection(db=None):
    database = db if db else _current_database
    if not database:
        raise Exception("No SACCO database selected.")

    # Get settings from the INI file
    cfg = get_db_config()
    print("Connected DB:", database)
    return pymysql.connect(
        host=cfg["host"],  # Now dynamic!
        user=cfg["user"],
        password=cfg["password"],
        port=int(cfg["port"]),
        database=database,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        connect_timeout=10,
    )
    # return conn


def initialize_master_database():
    conn = get_master_connection()
    cur = conn.cursor()

    queries = [
        """
        CREATE TABLE IF NOT EXISTS saccos (
            id INT AUTO_INCREMENT PRIMARY KEY,
            sacco_name VARCHAR(255),
            database_name VARCHAR(255),
            prefix VARCHAR(10),
            entry_fee DECIMAL(10,2) NOT NULL DEFAULT 500.00,
            min_share DECIMAL(10,2) NOT NULL DEFAULT 2000.00
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS permissions (
            perm_id INT AUTO_INCREMENT PRIMARY KEY,
            perm_name VARCHAR(100) UNIQUE,
            ui_element VARCHAR(100),
            action_type VARCHAR(50),
            category VARCHAR(50)
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS group_s (
            group_id INT AUTO_INCREMENT PRIMARY KEY,
            group_name VARCHAR(50) NOT NULL UNIQUE,
            description VARCHAR(255) DEFAULT '',
            edit_database TINYINT(1) DEFAULT 0
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS users (
            user_id VARCHAR(50) NOT NULL PRIMARY KEY,
            username VARCHAR(100) UNIQUE,
            full_name VARCHAR(100),
            password_hash VARCHAR(255),
            email VARCHAR(255),
            status VARCHAR(20),
            SNo INT,
            group_id INT,
            created_at DATETIME,
            updated_at DATETIME,
            must_change_pwd TINYINT(1) DEFAULT 1,
            created_by VARCHAR(100),
            FOREIGN KEY (group_id) REFERENCES group_s(group_id)
        );
        """,
        """
        CREATE TABLE IF NOT EXISTS group_permissions (
            group_id INT,
            perm_id INT,
            allowed TINYINT(1) DEFAULT 0,
            PRIMARY KEY (group_id, perm_id),
            FOREIGN KEY (group_id) REFERENCES group_s(group_id) ON DELETE CASCADE,
            FOREIGN KEY (perm_id) REFERENCES permissions(perm_id) ON DELETE CASCADE
        );
        """,
    ]

    for i, query in enumerate(queries):
        try:
            cur.execute(query)
        except Exception as e:
            print(f"Error in query {i}:\n{query}\n{e}")
            raise

    conn.commit()
    cur.close()
    conn.close()


def initialize_database(conn):
    # conn = get_connection()
    cur = conn.cursor()

    queries = [
        # ------------------ BANKS ------------------
        """
    CREATE TABLE IF NOT EXISTS banks (
        Bank_id INT AUTO_INCREMENT,
        Bank_Code VARCHAR(45) ,
        Bank_Name VARCHAR(45) UNIQUE,
        PRIMARY KEY (Bank_id)
    ) ENGINE=InnoDB;
    """,
        # ------------------ COMPANIES ------------------
        """
    CREATE TABLE IF NOT EXISTS companies (
        no INT AUTO_INCREMENT,
        comp_name VARCHAR(255),
        comp_code VARCHAR(50),
        PRIMARY KEY (no),
        UNIQUE KEY comp_name (comp_name)
    ) ;
    """,
        """
    CREATE TABLE loan_reversal_log (
        id INT AUTO_INCREMENT PRIMARY KEY,       
        Loan_no VARCHAR(50) NOT NULL,            
        reversed_by VARCHAR(100) NOT NULL,      
        reason TEXT NOT NULL,                    
        reversed_on DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP  
    );
    """,
        # ------------------ LEDGERS ------------------
        """
    CREATE TABLE IF NOT EXISTS ledgers (
        ledger_id INT AUTO_INCREMENT,
        ledger_code INT,
        ledger_name VARCHAR(100) NOT NULL,
        ledger_type ENUM('Income','Suspense','Expense','Liability','Asset','Equity','Bank','Company') DEFAULT 'Asset',
        category VARCHAR(45),
        description VARCHAR(255),
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (ledger_id),
        UNIQUE KEY ledger_name (ledger_name),
        UNIQUE KEY ledger_code_UNIQUE (ledger_code)
    ) ENGINE=InnoDB;
    """,
        # ------------------ MEMBER INFO ------------------
        """
    CREATE TABLE IF NOT EXISTS memberinfo (
        sno VARCHAR(10) NOT NULL,
        name VARCHAR(100) NOT NULL,
        national_id VARCHAR(20) NOT NULL,
        phone VARCHAR(20),
        email VARCHAR(100),
        payroll VARCHAR(20),
        account_type VARCHAR(20),
        company_name VARCHAR(255),
        company_code VARCHAR(10),
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        account_date DATE,
        monthly_contribution DECIMAL(12,2),
        maturity_date DATE,
        status ENUM('Active','New Member','Dormant') DEFAULT 'Active',
        Membership ENUM('member','non_member','existing'),
        created_by VARCHAR(100),
        updated_by VARCHAR(100),
        PRIMARY KEY (sno)
    ) ENGINE=InnoDB;
    """,
        # ------------------ NEXT OF KIN ------------------
        """
    CREATE TABLE IF NOT EXISTS next_of_kin (
        kin_id INT AUTO_INCREMENT,
        sno VARCHAR(10),
        kin_name VARCHAR(100) NOT NULL,
        relationship VARCHAR(50),
        id_cert VARCHAR(30),
        phone VARCHAR(20),
        address VARCHAR(200),
        percentage DECIMAL(5,2),
        age INT,
        PRIMARY KEY (kin_id),
        KEY sno (sno),
        CONSTRAINT next_of_kin_ibfk_1
            FOREIGN KEY (sno) REFERENCES memberinfo (sno)
            ON DELETE CASCADE
    ) ;
    """,
        # ------------------ SACCO DETAILS ------------------
        """
    CREATE TABLE IF NOT EXISTS sacco_details (
        name VARCHAR(150),
        address VARCHAR(250),
        reg_no VARCHAR(50),
        phone VARCHAR(50),
        email VARCHAR(100),
        logo_path VARCHAR(255),
        entry_fee DECIMAL(10,2) DEFAULT 500.00,
        min_share DECIMAL(10,2) DEFAULT 2000.00,
        Contr_Multiplier DECIMAL(10,2) DEFAULT 3.00
    ) ;
    """,
        # ------------------ LOAN TYPES ------------------
        """
    CREATE TABLE IF NOT EXISTS loan_types (
        id INT AUTO_INCREMENT,
        loan_type VARCHAR(100) NOT NULL,
        interest_rate DECIMAL(5,2) NOT NULL,
        PRIMARY KEY (id)
    ) ;
    """,
        # ------------------ LOAN SEQUENCE ------------------
        """
    CREATE TABLE IF NOT EXISTS loan_sequence (
        id TINYINT NOT NULL,
        last_val BIGINT NOT NULL,
        PRIMARY KEY (id)
    ) ;
    """,
        # ------------------ JOURNALS ------------------
        """
    CREATE TABLE IF NOT EXISTS journals (
        journal_id INT AUTO_INCREMENT,
        journal_code VARCHAR(20) NOT NULL,
        journal_date DATE NOT NULL,
        description VARCHAR(255),
        posted_by VARCHAR(100),
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY (journal_id),
        UNIQUE KEY journal_code (journal_code)
    ) ENGINE=InnoDB;
    """,
        # ------------------ JOURNAL ENTRIES ------------------
        """
    CREATE TABLE IF NOT EXISTS journal_entries (
        entry_id INT AUTO_INCREMENT,
        journal_id INT NOT NULL,
        ledger_id INT NOT NULL,
        member_no VARCHAR(20),
        description VARCHAR(100),
        debit DECIMAL(15,2) DEFAULT 0.00,
        credit DECIMAL(15,2) DEFAULT 0.00,
        folio_no VARCHAR(50),
        narration VARCHAR(50),
        PRIMARY KEY (entry_id),
        KEY journal_id (journal_id),
        KEY ledger_id (ledger_id),
        CONSTRAINT journal_entries_ibfk_1
            FOREIGN KEY (journal_id) REFERENCES journals (journal_id)
            ON DELETE CASCADE,
        CONSTRAINT journal_entries_ibfk_2
            FOREIGN KEY (ledger_id) REFERENCES ledgers (ledger_id)
    ) ;
    """,
        # ------------------ CASHBOOK ------------------
        """
    CREATE TABLE IF NOT EXISTS cashbook (
        trans_id BIGINT AUTO_INCREMENT,
        tx_date DATE,
        source_table VARCHAR(30),
        source_id VARCHAR(30),
        member_no VARCHAR(20),
        description VARCHAR(255),
        folio_no VARCHAR(50),
        debit_amount DECIMAL(12,2),
        credit_amount DECIMAL(12,2),
        debit_ledger_id INT,
        credit_ledger_id INT,
        mode_of_pmt VARCHAR(100),
        bank VARCHAR(45),
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        remarks VARCHAR(10),
        PRIMARY KEY (trans_id)
    ) ;
    
    

    """,
        # ------------------CONTRIBUTIONS----------------------
        """
    
    CREATE TABLE IF NOT EXISTS contributions (
      trans_no VARCHAR(50) NOT NULL PRIMARY KEY,
      trans_date DATE NOT NULL,
      sno VARCHAR(10) NOT NULL,
      amount DECIMAL(12, 2) NOT NULL,
      category VARCHAR(100),
      description VARCHAR(255) DEFAULT '',
      created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
      account VARCHAR(50),
      Bank VARCHAR(45),
      folio_no VARCHAR(50),
      posted_by VARCHAR(100),
      FOREIGN KEY (sno) REFERENCES memberinfo(sno)
    )ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
    """,
        # ------------------MEMBER LOANS----------------------
        """
    CREATE TABLE IF NOT EXISTS member_loans (
        Loan_no VARCHAR(50),
        Description VARCHAR(255) DEFAULT 'Loan',
        SNo VARCHAR(50) NOT NULL,
        Loan_Date DATE NOT NULL,
        Effective_date DATE NOT NULL,
        Loan_type VARCHAR(50) NOT NULL,
        Loan_Amt DECIMAL(12,2) NOT NULL,
        Int_rate DECIMAL(5,2) NOT NULL,
        Instalments INTEGER NOT NULL,
        Monthly_pay DECIMAL(12,2) NOT NULL,
        Total_Payable DECIMAL(12,2) NOT NULL,
        Expected_end_Date DATE NOT NULL,
        Status VARCHAR(50) DEFAULT 'Pending',
        account VARCHAR(50) DEFAULT 'Bank', 
        Bank VARCHAR(50),
        folio_no VARCHAR(10),
        p_roll_no VARCHAR(15) DEFAULT NULL,
        posted_by VARCHAR(50),
        reversal_reason VARCHAR(255),
        reversed_at DATETIME,
        instalment_avg DECIMAL(12,2),
        
        PRIMARY KEY (Loan_no),
        FOREIGN KEY (Bank) REFERENCES banks(Bank_Name),
        FOREIGN KEY (SNo) REFERENCES memberinfo(sno) 
    )ENGINE=InnoDB;
    """,
        # -------------------GUARANTORS-------------------
        """
    CREATE TABLE IF NOT EXISTS loan_guarantor (
        g_id INT AUTO_INCREMENT PRIMARY KEY,
        Dated TIMESTAMP DEFAULT NULL,
        Loan_no VARCHAR(25) NOT NULL,
        Guarantor_SNo VARCHAR(10) NOT NULL,
        Guaranteed_Amount DECIMAL(12,2) NOT NULL,
        Relieved DECIMAL(12,2) DEFAULT 0.00,
        Percentage DECIMAL(5,2) DEFAULT 0.00,
        FOREIGN KEY (Loan_no) REFERENCES member_loans(Loan_no) ON DELETE CASCADE ON UPDATE CASCADE,
        FOREIGN KEY (Guarantor_SNo) REFERENCES memberinfo(sno) ON DELETE CASCADE ON UPDATE CASCADE
    )
    """,
        """
    CREATE TABLE IF NOT EXISTS loan_repayment (
        repayment_id VARCHAR(50) NOT NULL PRIMARY KEY,
        category VARCHAR(50) DEFAULT NULL,
        Description VARCHAR(255) DEFAULT 'Loan Repayment',
        Loan_no VARCHAR(50) NOT NULL,
        repayment_date DATE NOT NULL,
        SNo VARCHAR(50) NOT NULL,
        payment_amount DECIMAL(12,2) NOT NULL,
        principal DECIMAL(12,2) NOT NULL DEFAULT 0.00,
        loan_interest DECIMAL(12,2) NOT NULL DEFAULT 0.00,
        remaining_balance DECIMAL(12,2) NOT NULL DEFAULT 0.00,
        account VARCHAR(50) DEFAULT 'Bank',
        Bank VARCHAR(50) DEFAULT NULL,
        folio_no VARCHAR(50) DEFAULT NULL,
        status VARCHAR(50),
        posted_by VARCHAR(100),
        FOREIGN KEY (Loan_no) REFERENCES member_loans(Loan_no) ,
        FOREIGN KEY (SNo) REFERENCES memberinfo(sno)
    )
    """,
        """
    CREATE TABLE member_accounts (
        id INT AUTO_INCREMENT PRIMARY KEY,
        member_sno VARCHAR(20) UNIQUE,
        username VARCHAR(100) UNIQUE,
        password_hash VARCHAR(255),
        active BOOLEAN DEFAULT TRUE,
        created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
        last_login DATETIME NULL,
        FOREIGN KEY (member_sno) REFERENCES memberinfo(sno)
    );
    """,
    ]

    for i, query in enumerate(queries):
        try:
            cur.execute(query)
        except Exception as e:
            print(f"Error in query {i}:\n{query}\n{e}")
            raise

    conn.commit()
    cur.close()
