"""電子署名（G05）: 証明書（.pfx）で PDF に署名する・署名を確かめる。UI 非依存。

- 自己署名の証明書を作る（自分用）。認証局が発行した .pfx も同じ方法で使える（提出用はこちらを選ぶだけ）
- 署名した PDF は、その後に書き換えると署名が無効になる（署名は「最後の保存」）
"""
from __future__ import annotations

import datetime as dt
import io
import os
from dataclasses import dataclass


class SignError(Exception):
    """利用者に表示してよい署名のエラー。"""


def create_self_signed_pfx(path: str, password: str, name: str, org: str = "", email: str = "",
                           years: int = 10) -> None:
    """自己署名の証明書（鍵つき）を .pfx として作る。"""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.hazmat.primitives.serialization import pkcs12
    from cryptography.x509.oid import NameOID

    if not name.strip():
        raise SignError("名前を入力してください")
    if not password:
        raise SignError("パスワードを入力してください")
    attrs = [x509.NameAttribute(NameOID.COMMON_NAME, name.strip())]
    if org.strip():
        attrs.append(x509.NameAttribute(NameOID.ORGANIZATION_NAME, org.strip()))
    if email.strip():
        attrs.append(x509.NameAttribute(NameOID.EMAIL_ADDRESS, email.strip()))
    subject = x509.Name(attrs)
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = dt.datetime.now(dt.timezone.utc) - dt.timedelta(minutes=5)
    cert = (x509.CertificateBuilder()
            .subject_name(subject).issuer_name(subject)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now)
            .not_valid_after(now + dt.timedelta(days=365 * years))
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(digital_signature=True, content_commitment=True,
                                         key_encipherment=False, data_encipherment=False, key_agreement=False,
                                         key_cert_sign=False, crl_sign=False, encipher_only=False,
                                         decipher_only=False), critical=True)
            .sign(key, hashes.SHA256()))
    data = pkcs12.serialize_key_and_certificates(
        name.strip().encode("utf-8"), key, cert, None,
        serialization.BestAvailableEncryption(password.encode("utf-8")))
    with open(path, "wb") as f:
        f.write(data)


def load_signer(pfx_path: str, password: str):
    from pyhanko.sign import signers
    try:
        signer = signers.SimpleSigner.load_pkcs12(pfx_file=pfx_path, passphrase=password.encode("utf-8"))
        if signer is None:   # pyHanko は失敗すると None を返す
            raise ValueError("load failed")
        return signer
    except FileNotFoundError:
        raise SignError("証明書のファイルが見つかりません")
    except Exception as e:
        raise SignError("証明書を開けませんでした。パスワードが違うか、証明書のファイルが壊れています"
                        f"（{type(e).__name__}）")


def signer_name(pfx_path: str, password: str) -> str:
    s = load_signer(pfx_path, password)
    return s.signing_cert.subject.human_friendly


def sign_pdf(src_pdf: str, dst_pdf: str, pfx_path: str, password: str, reason: str = "",
             location: str = "", visible: bool = False) -> None:
    """src_pdf に署名して dst_pdf に書く（同じパスは不可）。visible=True なら最終ページの右下に署名の枠を置く。"""
    from pyhanko.pdf_utils.incremental_writer import IncrementalPdfFileWriter
    from pyhanko.sign import fields, signers
    from pyhanko.stamp import TextStampStyle

    if os.path.normcase(os.path.abspath(src_pdf)) == os.path.normcase(os.path.abspath(dst_pdf)):
        raise SignError("署名前のファイルと同じ場所には書き出せません")
    signer = load_signer(pfx_path, password)
    try:
        with open(src_pdf, "rb") as f:
            w = IncrementalPdfFileWriter(f, strict=False)
            style = None
            if visible:
                import pymupdf as fitz
                d = fitz.open(src_pdf)
                try:
                    n = d.page_count - 1
                    r = d[n].mediabox
                finally:
                    d.close()
                box = (r.x1 - 220, r.y0 + 24, r.x1 - 24, r.y0 + 84)   # PDF 座標（左下が原点）
                fields.append_signature_field(w, fields.SigFieldSpec("Signature1", on_page=n, box=box))
                style = TextStampStyle(stamp_text="Digitally signed\n%(ts)s", border_width=1)
            meta = signers.PdfSignatureMetadata(field_name="Signature1", reason=reason or None,
                                                location=location or None)
            pdf_signer = signers.PdfSigner(meta, signer=signer, stamp_style=style)
            with open(dst_pdf, "wb") as out:
                pdf_signer.sign_pdf(w, output=out)
    except SignError:
        raise
    except Exception as e:
        raise SignError(f"署名できませんでした。{type(e).__name__}: {e}")


@dataclass
class SignatureInfo:
    field: str
    signer: str
    intact: bool          # 署名したあとに書き換えられていない（署名の数学的な確認）
    trusted: bool         # 信頼された認証局の証明書（自己署名は False）
    covers_all: bool      # 署名したあとの追記がない
    when: str
    note: str


def verify(path: str) -> list[SignatureInfo]:
    """ファイルの署名を確かめる。署名がなければ空のリスト。"""
    from pyhanko.pdf_utils.reader import PdfFileReader
    from pyhanko.sign.validation import validate_pdf_signature
    out = []
    try:
        with open(path, "rb") as f:
            r = PdfFileReader(f, strict=False)
            for sig in r.embedded_signatures:
                st = validate_pdf_signature(sig)
                cert = sig.signer_cert
                name = cert.subject.human_friendly if cert else "（不明）"
                when = ""
                if st.signer_reported_dt:
                    when = st.signer_reported_dt.astimezone().strftime("%Y-%m-%d %H:%M")
                ok = bool(st.intact and st.valid)
                full = getattr(st.coverage, "name", "") == "ENTIRE_FILE"
                note = "署名後の変更なし" if ok and full else ("署名後に追記あり" if ok else "署名後に書き換えられています")
                out.append(SignatureInfo(sig.field_name, name, ok, bool(st.trusted), full, when, note))
    except Exception as e:
        raise SignError(f"署名を確認できませんでした。{type(e).__name__}: {e}")
    return out
