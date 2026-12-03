"""Login sem diferenciar maiúsculas de minúsculas no nome de usuário (Makarios = makarios)."""
from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend


class LoginSemDistincaoDeCaixa(ModelBackend):
    def authenticate(self, request, username=None, password=None, **kwargs):
        User = get_user_model()
        if username is None:
            username = kwargs.get(User.USERNAME_FIELD)
        if username is None or password is None:
            return None
        username = username.strip()
        candidatos = list(User.objects.filter(**{f"{User.USERNAME_FIELD}__iexact": username})[:5])
        # Cadastros antigos podem ter nomes que só diferem na caixa: o idêntico tem prioridade.
        candidatos.sort(key=lambda u: u.get_username() != username)
        for usuario in candidatos:
            if usuario.check_password(password) and self.user_can_authenticate(usuario):
                return usuario
        if not candidatos:
            User().set_password(password)  # gasta o mesmo tempo, para não revelar se o usuário existe
        return None
