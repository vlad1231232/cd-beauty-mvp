from django import forms
from django.contrib.auth.models import User
from django.contrib.auth.forms import AuthenticationForm
from accounts.models import UserProfile
from salons.models import Master, MasterWork, Salon, SalonSphere, SalonSpecialization
from services.models import Service
from appointments.models import Appointment
from .utils import validate_phone


class AvatarUploadForm(forms.Form):
    """Форма загрузки аватара"""
    avatar = forms.ImageField(label='Аватар', required=False, widget=forms.FileInput(attrs={'accept': 'image/*'}))


class MasterPhotoUploadForm(forms.Form):
    """Форма загрузки фото мастера"""
    photo = forms.ImageField(label='Фото', required=False, widget=forms.FileInput(attrs={'accept': 'image/*'}))


class MasterWorkForm(forms.ModelForm):
    """Форма добавления работы мастера (портфолио)"""
    class Meta:
        model = MasterWork
        fields = ['image', 'title']
        widgets = {
            'image': forms.FileInput(attrs={'accept': 'image/*'}),
            'title': forms.TextInput(attrs={'placeholder': 'Подпись к фото (необязательно)'}),
        }
        labels = {'image': 'Фото работы', 'title': 'Подпись'}


class MasterServiceForm(forms.ModelForm):
    """Форма добавления/редактирования услуги мастером"""
    class Meta:
        model = Service
        fields = ['name', 'price', 'duration_minutes', 'image']
        widgets = {
            'name': forms.TextInput(attrs={'placeholder': 'Название услуги'}),
            'price': forms.NumberInput(attrs={'placeholder': 'Цена, ₽', 'min': 1}),
            'duration_minutes': forms.NumberInput(attrs={'placeholder': 'Длительность, мин', 'min': 5, 'max': 480}),
            'image': forms.FileInput(attrs={'accept': 'image/*'}),
        }
        labels = {
            'name': 'Название',
            'price': 'Цена (₽)',
            'duration_minutes': 'Длительность (мин)',
            'image': 'Изображение',
        }

    def clean_price(self):
        val = self.cleaned_data.get('price')
        if val is not None and val <= 0:
            raise forms.ValidationError('Цена должна быть больше 0')
        return val

    def clean_duration_minutes(self):
        val = self.cleaned_data.get('duration_minutes')
        if val is not None:
            if val < 5:
                raise forms.ValidationError('Длительность не менее 5 минут')
            if val > 480:
                raise forms.ValidationError('Длительность не более 8 часов (480 мин)')
        return val


class UserRegistrationForm(forms.Form):
    """Регистрация пользователя (клиента)"""
    name = forms.CharField(max_length=100, label='Имя', widget=forms.TextInput(attrs={'placeholder': 'Как к вам обращаться'}))
    email = forms.EmailField(label='Email', widget=forms.EmailInput(attrs={'placeholder': 'email@example.com'}))
    phone = forms.CharField(max_length=20, label='Телефон', widget=forms.TextInput(attrs={'placeholder': '+7 (999) 123-45-67'}))
    password = forms.CharField(label='Пароль', widget=forms.PasswordInput, min_length=8)
    password_confirm = forms.CharField(label='Повторите пароль', widget=forms.PasswordInput)

    def clean(self):
        data = super().clean()
        if data.get('password') != data.get('password_confirm'):
            raise forms.ValidationError({'password_confirm': 'Пароли не совпадают'})
        if data.get('email') and User.objects.filter(email=data['email']).exists():
            raise forms.ValidationError({'email': 'Этот email уже зарегистрирован'})
        return data


class MasterLoginForm(AuthenticationForm):
    username = forms.CharField(label='Email', widget=forms.TextInput(attrs={'placeholder': 'email@example.com'}))


class MasterRegistrationForm(forms.Form):
    name = forms.CharField(max_length=100, label='Имя', widget=forms.TextInput(attrs={'placeholder': 'Как к вам обращаться'}))
    email = forms.EmailField(label='Email', widget=forms.EmailInput(attrs={'placeholder': 'email@example.com'}))
    password = forms.CharField(label='Пароль', widget=forms.PasswordInput, min_length=8)
    password_confirm = forms.CharField(label='Повторите пароль', widget=forms.PasswordInput)
    slug = forms.SlugField(
        max_length=100,
        label='Ссылка на профиль',
        help_text='Только латиница, цифры и дефис. Например: anna-manikur',
        widget=forms.TextInput(attrs={'placeholder': 'anna-manikur'})
    )
    specialty = forms.CharField(max_length=150, required=False, label='Специализация', widget=forms.TextInput(attrs={'placeholder': 'Маникюр, наращивание...'}))
    phone = forms.CharField(max_length=20, required=False, label='Телефон', widget=forms.TextInput(attrs={'placeholder': '+7 (999) 123-45-67'}))

    def clean_slug(self):
        slug = self.cleaned_data.get('slug')
        if slug and Master.objects.filter(slug=slug).exists():
            raise forms.ValidationError('Эта ссылка уже занята. Выберите другую.')
        return slug

    def clean_phone(self):
        phone = self.cleaned_data.get('phone', '').strip()
        ok, err = validate_phone(phone, required=False)
        if not ok and err:
            raise forms.ValidationError(err)
        return phone

    def clean(self):
        data = super().clean()
        if data.get('password') != data.get('password_confirm'):
            raise forms.ValidationError({'password_confirm': 'Пароли не совпадают'})
        if data.get('email') and User.objects.filter(email=data['email']).exists():
            raise forms.ValidationError({'email': 'Этот email уже зарегистрирован'})
        return data


class CreateSalonBusinessForm(forms.Form):
    """Форма основной информации о бизнесе (шаг 3 мастера создания салона)"""
    salon_name = forms.CharField(
        max_length=150,
        label='Название салона',
        widget=forms.TextInput(attrs={'placeholder': 'Введите название'})
    )
    country = forms.CharField(
        max_length=100,
        initial='Россия',
        label='Страна',
        widget=forms.TextInput(attrs={'placeholder': 'Россия'})
    )
    city = forms.CharField(
        max_length=100,
        label='Город',
        widget=forms.TextInput(attrs={'placeholder': 'Введите город'})
    )
    street = forms.CharField(
        max_length=150,
        required=False,
        label='Улица',
        widget=forms.TextInput(attrs={'placeholder': 'Введите улицу'})
    )
    house = forms.CharField(
        max_length=20,
        required=False,
        label='Дом',
        widget=forms.TextInput(attrs={'placeholder': 'Введите дом'})
    )
    postal_code = forms.CharField(
        max_length=20,
        required=False,
        label='Индекс',
        widget=forms.TextInput(attrs={'placeholder': 'Введите индекс'})
    )
    phone = forms.CharField(
        max_length=30,
        label='Телефон',
        widget=forms.TextInput(attrs={'placeholder': '+7 (999) 123-45-67'})
    )
    promo_code = forms.CharField(
        max_length=50,
        required=False,
        label='Промокод',
        widget=forms.TextInput(attrs={'placeholder': 'Введите промокод'})
    )
    accept_terms = forms.BooleanField(
        required=True,
        label='Я принимаю условия Пользовательского соглашения и Политики конфиденциальности'
    )
    accept_mailing = forms.BooleanField(
        required=False,
        initial=False,
        label='Согласен на получение информационно-рекламной рассылки'
    )

    def clean_salon_name(self):
        name = self.cleaned_data.get('salon_name', '').strip()
        if not name:
            raise forms.ValidationError('Введите название салона')
        return name

    def clean_phone(self):
        phone = self.cleaned_data.get('phone', '').strip()
        ok, err = validate_phone(phone, required=True)
        if not ok:
            raise forms.ValidationError(err)
        return phone


class AddMasterToSalonForm(forms.Form):
    """Форма добавления мастера в салон"""
    name = forms.CharField(max_length=100, label='Имя мастера', widget=forms.TextInput(attrs={'placeholder': 'Как зовут мастера'}))
    slug = forms.SlugField(max_length=100, label='Ссылка на профиль', widget=forms.TextInput(attrs={'placeholder': 'anna-manikur'}))
    specialty = forms.CharField(max_length=150, required=False, label='Специализация', widget=forms.TextInput(attrs={'placeholder': 'Маникюр, педикюр...'}))
    phone = forms.CharField(max_length=20, required=False, label='Телефон', widget=forms.TextInput(attrs={'placeholder': '+7 (999) 123-45-67'}))

    def __init__(self, *args, salon=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.salon = salon

    def clean_slug(self):
        slug = self.cleaned_data.get('slug')
        if slug and Master.objects.filter(slug=slug).exists():
            raise forms.ValidationError('Эта ссылка уже занята.')
        return slug

    def clean_phone(self):
        phone = self.cleaned_data.get('phone', '').strip()
        ok, err = validate_phone(phone, required=False)
        if not ok and err:
            raise forms.ValidationError(err)
        return phone


class MasterWorkingHoursForm(forms.Form):
    """Форма настройки рабочего времени мастера"""
    work_from = forms.TimeField(
        label='Работа с',
        widget=forms.TimeInput(attrs={'type': 'time', 'step': '1800'})
    )
    work_to = forms.TimeField(
        label='Работа до',
        widget=forms.TimeInput(attrs={'type': 'time', 'step': '1800'})
    )

    def clean(self):
        data = super().clean()
        work_from = data.get('work_from')
        work_to = data.get('work_to')
        if work_from and work_to and work_from >= work_to:
            raise forms.ValidationError('Время «до» должно быть позже времени «с».')
        return data


class AppointmentEditForm(forms.Form):
    """Форма редактирования записи мастером"""
    client_name = forms.CharField(max_length=100, label='Имя клиента', widget=forms.TextInput(attrs={'placeholder': 'Имя'}))
    client_phone = forms.CharField(max_length=20, label='Телефон', widget=forms.TextInput(attrs={'placeholder': '+7 (999) 123-45-67'}))
    date = forms.DateField(label='Дата', widget=forms.DateInput(attrs={'type': 'date'}))
    time = forms.TimeField(label='Время', widget=forms.TimeInput(attrs={'type': 'time', 'step': '1800'}))
    comment = forms.CharField(required=False, label='Комментарий', widget=forms.Textarea(attrs={'rows': 2, 'placeholder': 'Пожелания...'}))

    def __init__(self, *args, master=None, appointment=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.master = master
        self.appointment = appointment
        if master:
            svc_list = list(master.services.all()) if master.services.exists() else (
                list(Service.objects.filter(salon=master.salon)) if master.salon else []
            )
            self.fields['services'] = forms.MultipleChoiceField(
                required=False,
                label='Услуги',
                widget=forms.CheckboxSelectMultiple,
                choices=[(s.id, f'{s.name} — {s.price} ₽') for s in svc_list]
            )

    def clean_client_phone(self):
        phone = self.cleaned_data.get('client_phone', '').strip()
        ok, err = validate_phone(phone, required=True)
        if not ok:
            raise forms.ValidationError(err)
        return phone

    def clean(self):
        data = super().clean()
        if not self.master or not self.appointment:
            return data
        date_obj = data.get('date')
        time_obj = data.get('time')
        if date_obj and time_obj:
            qs = Appointment.objects.filter(
                master=self.master, date=date_obj, time=time_obj
            ).exclude(status='cancelled').exclude(id=self.appointment.id)
            if qs.exists():
                raise forms.ValidationError('На это время уже есть другая запись. Выберите другое время.')
        return data
