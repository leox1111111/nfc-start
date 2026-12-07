import org.jetbrains.kotlin.gradle.dsl.JvmTarget

plugins {
    id("com.android.application")
    id("org.jetbrains.kotlin.android")
    id("org.jetbrains.kotlin.plugin.compose")
    id("org.jetbrains.kotlin.plugin.serialization")
}

android {
    namespace = "io.github.leox1111111.nfcstart"
    compileSdk = 36

    defaultConfig {
        applicationId = "io.github.leox1111111.nfcstart"
        minSdk = 26
        targetSdk = 36
        versionCode = 6
        versionName = "0.6.0"
    }

    // Stały klucz w repozytorium: każdy build (lokalny i z GitHub Actions) ma ten sam podpis,
    // więc nowe wersje instalują się jako aktualizacja, bez utraty danych.
    signingConfigs {
        create("nfcstart") {
            storeFile = file("nfcstart.keystore")
            storePassword = "nfcstart"
            keyAlias = "nfcstart"
            keyPassword = "nfcstart"
        }
    }

    buildTypes {
        debug {
            signingConfig = signingConfigs.getByName("nfcstart")
        }
        release {
            isMinifyEnabled = false
            signingConfig = signingConfigs.getByName("nfcstart")
        }
    }

    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_17
        targetCompatibility = JavaVersion.VERSION_17
    }

    buildFeatures {
        compose = true
        buildConfig = true
    }
}

kotlin {
    compilerOptions {
        jvmTarget.set(JvmTarget.JVM_17)
    }
}

dependencies {
    val composeBom = platform("androidx.compose:compose-bom:2025.12.01")
    implementation(composeBom)
    implementation("androidx.compose.ui:ui")
    implementation("androidx.compose.material3:material3")
    implementation("androidx.compose.material:material-icons-core")
    implementation("androidx.compose.ui:ui-tooling-preview")
    debugImplementation("androidx.compose.ui:ui-tooling")

    implementation("androidx.core:core-ktx:1.17.0")
    implementation("androidx.activity:activity-compose:1.11.0")
    implementation("androidx.lifecycle:lifecycle-viewmodel-compose:2.9.4")
    implementation("androidx.lifecycle:lifecycle-runtime-compose:2.9.4")
    implementation("androidx.work:work-runtime-ktx:2.10.5")
    implementation("androidx.datastore:datastore-preferences:1.1.7")

    implementation("org.jetbrains.kotlinx:kotlinx-serialization-json:1.9.0")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("com.journeyapps:zxing-android-embedded:4.3.0")
    implementation("sh.calvin.reorderable:reorderable:2.5.1")

    testImplementation("junit:junit:4.13.2")
}
