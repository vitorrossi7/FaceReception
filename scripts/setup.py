"""Baixa biblioteca e pesos públicos. Execute uma vez com acesso à internet."""
import hashlib
import json
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1] / 'app'

MODEL_COMMIT = 'a86f011d72124e5fb93e59d5c4ab98f699dd5c9c'
SHA256 = {
    'models/face_landmark_68_tiny_model-shard1': 'b98e9f2f7da76f8a6dda9741a36ed485b224b889d552de2b2c1bb16217f67bfc',
    'models/face_landmark_68_tiny_model-weights_manifest.json': '3c63b8984302c187b218d9ef5aa149ed8c2c7fa3fe54db078614692bc48d153c',
    'models/face_recognition_model-shard1': '412566a2b8d814d84c60b8055ec5d3b3b2328ef7cd7853384e03ec3db7b053d8',
    'models/face_recognition_model-shard2': '69350fdecd845c532e44dd8f7d0521c773505ef46b87cc34f46640a0cc334ecc',
    'models/face_recognition_model-weights_manifest.json': '6619f4126f845c1f7857f39cbd79565f375734f46e0dd25d9602f8dc21cda9f5',
    'models/tiny_face_detector_model-shard1': 'b7503ce7df31039b1c43316a9b865cab6a70dd748cc602d3fa28b551503c3871',
    'models/tiny_face_detector_model-weights_manifest.json': '14c60659a31b6b7b1320077171b8f8adcb24ef0e62dde62ce603bcb49a1b49b5',
    'vendor/face-api.min.js': '5d66ec95338d7fcc365ce15481b8599baf4b6e22c9a624b76d4ca821a669a659',
}


def download(url, target):
    relative_path = target.relative_to(ROOT).as_posix()
    expected = SHA256[relative_path]
    if target.is_file() and hashlib.sha256(target.read_bytes()).hexdigest() == expected:
        print(f'Verificado: {relative_path}')
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    with urlopen(url, timeout=120) as response:
        content = response.read()
    if hashlib.sha256(content).hexdigest() != expected:
        raise ValueError(f'SHA-256 divergente para {relative_path}.')
    temporary = target.with_suffix(target.suffix + '.tmp')
    temporary.write_bytes(content)
    temporary.replace(target)
    print(f'Pronto: {target.relative_to(ROOT)}')


def main():
    download('https://cdn.jsdelivr.net/npm/face-api.js@0.22.2/dist/face-api.min.js', ROOT / 'vendor/face-api.min.js')
    base = f'https://raw.githubusercontent.com/justadudewhohacks/face-api.js/{MODEL_COMMIT}/weights/'
    for model in ('tiny_face_detector', 'face_landmark_68_tiny', 'face_recognition'):
        name = f'{model}_model-weights_manifest.json'
        target = ROOT / 'models' / name
        download(base + name, target)
        for group in json.loads(target.read_text()):
            for shard in group['paths']:
                if Path(shard).name != shard:
                    raise ValueError('Nome de arquivo inesperado no manifesto.')
                download(base + shard, ROOT / 'models' / shard)
    print('Instalação concluída. Execute: python3 server.py')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        raise SystemExit(f'Não foi possível concluir o download: {error}. Verifique sua conexão e tente novamente.')
