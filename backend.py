# API Backend para Contexto Game
# Flask API que usa Word2Vec NILC para cálculos reais de similaridade

from flask import Flask, jsonify, request
from flask_cors import CORS
from gensim.models import KeyedVectors
import random
import os
import re
import unicodedata
import threading
import time
import json
import logging
from datetime import datetime

app = Flask(__name__)
CORS(app)  # Permitir requisições do frontend

# Configurar logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class ContextoAPI:
    def __init__(self, model_path=None):
        self.model = None
        self.word_list = []
        self.current_games = {}  # Armazenar jogos ativos por sessão
        self.model_loaded = False
        
        if model_path and os.path.exists(model_path):
            self.load_model_async(model_path)
    
    def load_model_async(self, model_path):
        """Carrega modelo em thread separada"""
        def load():
            try:
                logger.info(f"Carregando modelo Word2Vec: {model_path}")
                self.model = KeyedVectors.load_word2vec_format(model_path)
                self.word_list = self.filter_vocabulary()
                self.model_loaded = True
                logger.info(f"Modelo carregado! Vocabulário: {len(self.word_list)} palavras")
            except Exception as e:
                logger.error(f"Erro ao carregar modelo: {e}")
                self.model_loaded = False
        
        thread = threading.Thread(target=load)
        thread.daemon = True
        thread.start()
    
    def filter_vocabulary(self):
        """Filtra vocabulário para palavras válidas"""
        if not self.model:
            return []
        
        valid_words = []
        for word in self.model.key_to_index.keys():
            if self.is_valid_game_word(word):
                valid_words.append(word.lower())
        
        return sorted(list(set(valid_words)))
    
    def is_valid_game_word(self, word):
        """Verifica se palavra é válida para o jogo"""
        if len(word) < 3 or len(word) > 15:
            return False
        
        
        if not re.match(r'^[a-záàâãéêíóôõúçñ]+$', word, re.IGNORECASE):
            return False
        
        # Excluir palavras muito raras
        exclude_patterns = [
            r'^\d', r'[_\-\.]', r'^(aa|bb|cc|dd|ee|ff|gg|hh)',
        ]
        
        for pattern in exclude_patterns:
            if re.search(pattern, word, re.IGNORECASE):
                return False
        
        return True
    
    def normalize_word(self, word):
        """Normaliza palavra"""
        word = unicodedata.normalize('NFD', word)
        word = ''.join(c for c in word if unicodedata.category(c) != 'Mn')
        return word.lower().strip()
    
    def calculate_similarity(self, word1, word2):
        """Calcula similaridade usando Word2Vec"""
        if not self.model:
            return 0.0
        
        try:
            variations1 = [word1, self.normalize_word(word1), word1.lower()]
            variations2 = [word2, self.normalize_word(word2), word2.lower()]
            
            best_similarity = 0.0
            
            for v1 in variations1:
                for v2 in variations2:
                    if v1 in self.model and v2 in self.model:
                        sim = self.model.similarity(v1, v2)
                        best_similarity = max(best_similarity, sim)
            
            return max(0.0, best_similarity)
            
        except Exception as e:
            logger.warning(f"Erro calculando similaridade: {e}")
            return 0.0
    
    def get_similar_words(self, word, top_n=10):
        """Retorna palavras similares"""
        if not self.model or word not in self.model:
            return []
        
        try:
            similar = self.model.most_similar(word, topn=top_n*2)
            valid_similar = []
            
            for similar_word, similarity in similar:
                if self.is_valid_game_word(similar_word) and len(valid_similar) < top_n:
                    valid_similar.append((similar_word.lower(), similarity))
            
            return valid_similar
        except:
            return []

# Instância global da API
contexto_api = ContextoAPI()

@app.route('/api/status')
def api_status():
    """Status da API e modelo"""
    return jsonify({
        'status': 'online',
        'model_loaded': contexto_api.model_loaded,
        'vocabulary_size': len(contexto_api.word_list),
        'timestamp': datetime.now().isoformat()
    })

@app.route('/api/load_model', methods=['POST'])
def load_model():
    """Carrega modelo Word2Vec"""
    data = request.get_json()
    model_path = data.get('model_path')
    
    if not model_path or not os.path.exists(model_path):
        return jsonify({'error': 'Caminho do modelo inválido'}), 400
    
    contexto_api.load_model_async(model_path)
    return jsonify({'message': 'Carregamento do modelo iniciado'})

@app.route('/api/new_game', methods=['POST'])
def new_game():
    """Inicia novo jogo"""
    if not contexto_api.model_loaded:
        return jsonify({'error': 'Modelo não carregado'}), 400
    
    data = request.get_json() or {}
    session_id = data.get('session_id', str(random.randint(100000, 999999)))
    difficulty = data.get('difficulty', 'normal')
    
    word_list_by_freq = [w for w in contexto_api.model.index_to_key if w in contexto_api.word_list]
    total_words = len(word_list_by_freq)

    if difficulty == 'easy':
        # Pega as 30% palavras mais comuns
        word_pool = word_list_by_freq[:int(total_words * 0.3)]
    elif difficulty == 'hard':
        # Pega as 40% palavras mais raras
        word_pool = word_list_by_freq[int(total_words * 0.6):]
    else: # normal
        # Pega o "meio" do vocabulário, nem tão comuns, nem tão raras
        word_pool = word_list_by_freq[int(total_words * 0.2):int(total_words * 0.7)]
        
    target_word = random.choice(word_pool)
    
    # Armazenar jogo
    contexto_api.current_games[session_id] = {
        'target_word': target_word,
        'guesses': [],
        'similarities': {},
        'difficulty': difficulty,
        'start_time': datetime.now().isoformat(),
        'active': True
    }
    
    return jsonify({
        'session_id': session_id,
        'message': 'Novo jogo iniciado!',
        'difficulty': difficulty,
        'word_length': len(target_word),
        'vocabulary_size': len(word_pool)
    })

@app.route('/api/guess', methods=['POST'])
def make_guess():
    """Processa palpite"""
    if not contexto_api.model_loaded:
        return jsonify({'error': 'Modelo não carregado'}), 400
    
    data = request.get_json()
    session_id = data.get('session_id')
    word = data.get('word', '').lower().strip()
    
    if not session_id or session_id not in contexto_api.current_games:
        return jsonify({'error': 'Sessão inválida'}), 400
    
    game = contexto_api.current_games[session_id]
    if not game['active']:
        return jsonify({'error': 'Jogo não está ativo'}), 400
    
    target_word = game['target_word']
    
    # Verificar se acertou
    if contexto_api.normalize_word(word) == contexto_api.normalize_word(target_word):
        game['active'] = False
        attempts = len(game['guesses']) + 1
        
        return jsonify({
            'result': 'win',
            'message': f'Parabéns! Você acertou!',
            'target_word': target_word,
            'attempts': attempts,
            'similarity': 1.0,
            'position': 1
        })
    
    # Verificar se já tentou
    if word in game['guesses']:
        return jsonify({'error': 'Palavra já tentada'}), 400
    
    # Verificar se palavra existe
    word_found = False
    for variation in [word, contexto_api.normalize_word(word)]:
        if variation in contexto_api.word_list or (contexto_api.model and variation in contexto_api.model):
            word_found = True
            break
    
    if not word_found:
        # Sugerir palavras similares
        suggestions = random.sample(contexto_api.word_list[:100], 5)
        return jsonify({
            'error': 'Palavra não encontrada no vocabulário',
            'suggestions': suggestions
        }), 400
    
    # Calcular similaridade
    similarity = contexto_api.calculate_similarity(target_word, word)
    game['guesses'].append(word)
    game['similarities'][word] = similarity
    
    # Calcular posição no ranking
    sorted_guesses = sorted(game['similarities'].items(), key=lambda x: x[1], reverse=True)
    position = next(i for i, (w, s) in enumerate(sorted_guesses) if w == word) + 1
    
    # Determinar feedback
    if similarity >= 0.7:
        feedback_type = 'hot'
        feedback_message = 'MUITO QUENTE!'
        feedback_emoji = '🔥'
    elif similarity >= 0.5:
        feedback_type = 'warm'
        feedback_message = 'QUENTE!'
        feedback_emoji = '♨️'
    elif similarity >= 0.3:
        feedback_type = 'lukewarm'
        feedback_message = 'MORNO'
        feedback_emoji = '🌡️'
    elif similarity >= 0.15:
        feedback_type = 'cold'
        feedback_message = 'FRIO'
        feedback_emoji = '🧊'
    else:
        feedback_type = 'freezing'
        feedback_message = 'MUITO FRIO'
        feedback_emoji = '❄️'
    
    # Calcular percentil aproximado
    # Percentil mais consistente
    percentile = similarity * 100    
    return jsonify({
        'result': 'continue',
        'word': word,
        'similarity': round(similarity, 4),
        'position': position,
        'total_guesses': len(game['guesses']),
        'feedback_type': feedback_type,
        'feedback_message': feedback_message,
        'feedback_emoji': feedback_emoji,
        'percentile': round(percentile, 1),
        'best_similarity': max(game['similarities'].values()) if game['similarities'] else 0
    })

@app.route('/api/hint', methods=['POST'])
def get_hint():
    """Fornece dica"""
    data = request.get_json()
    session_id = data.get('session_id')
    
    if not session_id or session_id not in contexto_api.current_games:
        return jsonify({'error': 'Sessão inválida'}), 400
    
    game = contexto_api.current_games[session_id]
    target_word = game['target_word']
    
    # Tentar encontrar palavra relacionada
    similar_words = contexto_api.get_similar_words(target_word, 10)
    
    if similar_words:
        # Filtrar palavras já tentadas
        unused_similar = [w for w, s in similar_words if w not in game['guesses']]
        if unused_similar:
            hint_word = random.choice(unused_similar[:3])
            hint_message = f"Uma palavra relacionada é '{hint_word.upper()}'"
        else:
            hint_message = f"A palavra tem {len(target_word)} letras"
    else:
        hint_message = f"A palavra tem {len(target_word)} letras"
    
    return jsonify({
        'hint': hint_message,
        'word_length': len(target_word)
    })

@app.route('/api/ranking', methods=['POST'])
def get_ranking():
    """Retorna ranking dos palpites"""
    data = request.get_json()
    session_id = data.get('session_id')
    top_n = data.get('top_n', 10)
    
    if not session_id or session_id not in contexto_api.current_games:
        return jsonify({'error': 'Sessão inválida'}), 400
    
    game = contexto_api.current_games[session_id]
    
    if not game['similarities']:
        return jsonify({'ranking': []})
    
    # Ordenar por similaridade
    sorted_guesses = sorted(game['similarities'].items(), key=lambda x: x[1], reverse=True)
    
    ranking = []
    for i, (word, similarity) in enumerate(sorted_guesses[:top_n]):
        ranking.append({
            'position': i + 1,
            'word': word.upper(),
            'similarity': round(similarity, 4),
            'percentage': round(similarity * 100, 1)
        })
    
    return jsonify({'ranking': ranking})

@app.route('/api/game_stats', methods=['POST'])
def get_game_stats():
    """Retorna estatísticas do jogo"""
    data = request.get_json()
    session_id = data.get('session_id')
    
    if not session_id or session_id not in contexto_api.current_games:
        return jsonify({'error': 'Sessão inválida'}), 400
    
    game = contexto_api.current_games[session_id]
    
    best_similarity = max(game['similarities'].values()) if game['similarities'] else 0
    
    return jsonify({
        'total_guesses': len(game['guesses']),
        'best_similarity': round(best_similarity, 4),
        'best_percentage': round(best_similarity * 100, 1),
        'difficulty': game['difficulty'],
        'active': game['active'],
        'start_time': game['start_time']
    })

@app.route('/api/vocabulary_sample')
def vocabulary_sample():
    """Retorna amostra do vocabulário"""
    if not contexto_api.model_loaded:
        return jsonify({'error': 'Modelo não carregado'}), 400
    
    sample_size = min(50, len(contexto_api.word_list))
    sample_words = random.sample(contexto_api.word_list, sample_size)
    
    return jsonify({
        'total_words': len(contexto_api.word_list),
        'sample': sorted(sample_words),
        'sample_size': len(sample_words)
    })

@app.errorhandler(404)
def not_found(error):
    return jsonify({'error': 'Endpoint não encontrado'}), 404

@app.errorhandler(500)
def internal_error(error):
    return jsonify({'error': 'Erro interno do servidor'}), 500

if __name__ == '__main__':
    # Configuração para desenvolvimento
    import argparse
    
    parser = argparse.ArgumentParser(description='Contexto Game API')
    parser.add_argument('--model', type=str, help='Caminho para o modelo Word2Vec')
    parser.add_argument('--port', type=int, default=5000, help='Porta da API')
    parser.add_argument('--debug', action='store_true', help='Modo debug')
    
    args = parser.parse_args()
    
    # Carregar modelo se fornecido
    if args.model:
        contexto_api.load_model_async(args.model)
        print(f"🔄 Carregando modelo: {args.model}")
        print("⏳ O modelo será carregado em background...")
    
    print("🚀 Iniciando Contexto Game API")
    print(f"📡 API rodando em: http://localhost:{args.port}")
    print("📋 Endpoints disponíveis:")
    print("   GET  /api/status - Status da API")
    print("   POST /api/new_game - Novo jogo")
    print("   POST /api/guess - Fazer palpite")
    print("   POST /api/hint - Obter dica")
    print("   POST /api/ranking - Ver ranking")
    print("   POST /api/game_stats - Estatísticas")
    print("   GET  /api/vocabulary_sample - Amostra vocabulário")
    
    app.run(debug=args.debug, host='0.0.0.0', port=args.port)